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
  its point's name. Nothing moves a row that is too long for the sheet to
  another sheet. When a line leaves such a row for the right rail, the
  rail stands right of the row's end, past the frame.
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
3. `_Xs` gives each glyph, each lane of a net and each name its x. It
   states each rule as a constraint in a `Graph` (`ferrule.graph`), and
   the graph is solved once.
4. `_draw()` adds each line to a `Board` (`ferrule.board`), and the board
   finds the dots and the hops. The board raises `Short` for a line that
   would short to another point. That is a bug in ferrule, so the render
   stops (decisions #140).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Sequence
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
from ferrule.graph import Graph
from ferrule.rungs import Anchor as RungAnchor
from ferrule.rungs import (
    Channel,
    Column,
    Glyph,
    Label,
    LaneOf,
    Name,
    NameOf,
    Net,
    PinOf,
    Run,
    Rungs,
    Spot,
    rungs,
)
from ferrule.scene import Anchor, Box, Font
from ferrule.style import STYLE, Style

# A variable of a sheet's constraint graph, and how far right of it a place is.
_Term = tuple[int, float]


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
    """Return where each part, wire, mark and label of every sheet of *built* goes."""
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
    """The x of each glyph, lane and name of one sheet's rung tree, from a constraint graph.

    Each column, each channel, each rail and each name has a variable in a
    `Graph`. Each rule of the layout is a constraint between them, so the
    order in which the rules are stated does not matter. `x`, `glyph` and
    `net` return the solved values.

    These are the rules, each stated once:

    - `_lead`: the room that a lead leaves for its texts.
    - `_channel`: where the lanes of a split or of a row's drops start.
    - `_join`: where the lanes of a join start.
    - `_rails`: where the rails of a block and the parts that start it stand.
    - `_name`: where a line starts at a name.
    - `_ends`: where the end columns and the right rails stand.
    """

    def __init__(self, built: BuiltProject, found: Rungs, ys: list[float], style: Style) -> None:
        st = style
        self.found = found
        self.ys = ys
        self.st = st
        self.names: dict[str, str | None] = {p.id: p.name for p in built.points}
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
        rails_of = {s.glyph for c in found.channels for s in c.slots if isinstance(s, PinOf)}
        # The drops channel after each part that starts a block, where its lines drop.
        self.drops_of = {
            a.glyph: c.id
            for c in found.channels
            if c.kind == "drops"
            for a in c.after
            if isinstance(a, PinOf) and a.glyph in rails_of
        }
        self.named = {(lb.at, lb.track): lb for lb in found.labels if lb.kind == "name"}
        self.named_at = {lb.at: lb for lb in found.labels if lb.kind == "name"}
        self.rail_text = {lb.net: lb.text for lb in found.labels if lb.kind == "rail"}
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
        # A line of a row that brings fewer lines than its block reaches the drop from a
        # rail. The first body item starts from the same rail on the same track, so it
        # stands right of the drop too.
        for run in found.runs:
            if run.open or not isinstance(run.end, LaneOf):
                continue
            if found.channels[found.nets[run.end.net].channel].kind == "drops":
                passed = self.passes.setdefault((run.start, run.track), [])
                if run.end.net not in passed:
                    passed.append(run.end.net)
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
        self.lane = self._return_lanes()

        # One variable for each x that the sheet has to find.
        g = self.graph = Graph()
        grid = st.grid
        self.left_rail = g.var("the left rail")
        g.at_least(self.left_rail, st.margin + st.zone_band + st.rail_inset, "the sheet's frame")
        self.ret = g.var("the right rail")
        self.column = [
            g.var(f"{c.kind} column {c.id}", None if c.kind == "sources" else grid)
            for c in found.columns
        ]
        # A channel of rails has a variable only inside another block, where its rails
        # start right of the lines that the block starts from.
        self.channel = [
            g.var(f"{c.kind} channel {c.id}", grid)
            if c.kind != "returns" and (c.kind != "rails" or c.after)
            else None
            for c in found.channels
        ]
        self.rail = {
            n: g.var(f"rail {n}") for c in found.channels if c.kind == "rails" for n in c.nets
        }
        self.name = [g.var(f"name {n.id}", grid) for n in found.names]

        for column in found.columns:
            self._column(column)
        for channel in found.channels:
            match channel.kind:
                case "drops" | "split":
                    self._channel(channel)
                case "join":
                    self._join(channel)
                case "rails":
                    self._rails(channel)
                case "returns":
                    pass
        for name in found.names:
            self._name(name)
        self._ends()
        self.values = g.solve()
        self.ret_x = self.values[self.ret]

    # ── The solved places ─────────────────────────────────────────────

    def x(self, anchor: RungAnchor) -> float:
        """Return the x of *anchor*."""
        var, offset = self._term(anchor)
        return self.values[var] + offset

    def net(self, net: int) -> float:
        """Return the x of the lane of *net*."""
        return self.x(LaneOf(net))

    def glyph(self, glyph: int) -> float:
        """Return the x of the left side of *glyph*."""
        return self.x(PinOf(glyph, "in", 0))

    def width(self, glyph: int) -> float:
        found = self.found.glyphs[glyph]
        st = self.st
        if found.kind == "arrow":
            return st.symbols.width
        nc = found.ref.nc if found.ref is not None else False
        return symbols.symbol(found.symbol, len(found.tracks), nc, st).width

    # ── Variables ─────────────────────────────────────────────────────

    def _term(self, anchor: RungAnchor) -> _Term:
        """Return the variable that places *anchor*, and how far right of it the anchor is."""
        gap = self.st.line_gap
        match anchor:
            case PinOf():
                glyph = self.found.glyphs[anchor.glyph]
                column = self.found.columns[glyph.column]
                # Every part that starts a block ends at the x of its column.
                offset = -self.width(glyph.id) if column.kind == "sources" else 0.0
                if anchor.side == "out":
                    offset += self.width(glyph.id)
                return self.column[column.id], offset
            case LaneOf():
                net = self.found.nets[anchor.net]
                channel = self.found.channels[net.channel]
                if channel.kind == "rails":
                    return self.rail[net.id], 0.0
                if channel.kind == "returns":
                    return self.ret, -self.lane[net.id] * gap
                return self._lane(channel.id, net.lane)
            case Spot():
                if anchor.channel is None:
                    return self.left_rail, anchor.lane * gap
                return self._lane(anchor.channel, anchor.lane)
            case NameOf():
                return self.name[anchor.name], 0.0
        assert_never(anchor)

    def _lane(self, channel: int, lane: int) -> _Term:
        var = self.channel[channel]
        assert var is not None, channel
        return var, lane * self.st.line_gap

    def _after(self, var: int, term: _Term, gap: float, reason: str) -> None:
        """Constrain *var* to be at least *gap* right of *term*."""
        self.graph.after(var, term[0], term[1] + gap, reason)

    def _need(
        self, var: int, terms: Sequence[_Term], rule: Callable[[list[float]], float], reason: str
    ) -> None:
        """Constrain *var* to be at least what *rule* returns for the xs of *terms*."""
        offsets = [offset for _, offset in terms]

        def shifted(*values: float) -> float:
            return rule([v + o for v, o in zip(values, offsets, strict=True)])

        self.graph.rule(var, [v for v, _ in terms], shifted, reason)

    # ── Columns ───────────────────────────────────────────────────────

    def _column(self, column: Column) -> None:
        st = self.st
        glyphs = [self.found.glyphs[g] for g in column.glyphs]
        var = self.column[column.id]
        match column.kind:
            case "sources" | "end":
                # `_rails` places the parts that start a block, and `_ends` the end columns.
                pass
            case "lead" | "group":
                runs, pins = self._into(glyphs)
                symbol = "terminal" if column.kind == "group" else glyphs[0].symbol
                self._lead(var, runs, pins, symbol, "a lead's length past the line before it")
            case "return":
                (glyph,) = glyphs
                run = self.into[(glyph.id, 0)]
                self._after(var, self._term(run.start), st.lead / 2, "half a lead past its pin")

    def _ends(self) -> None:
        """Place the end columns and the right rails.

        Each end column stands a lead's length past its row, or further right
        where the sheet's end x is. Each is centred on that x, unless its row
        is too long. The right rail stands on the first zone line that leaves
        the end columns and the texts right of them their room. Nothing moves
        a row that is too long for the sheet to another sheet. The right rail
        then stands right of the row's end column, past the frame, so that the
        line from a Return pin to the rail still runs to the right.
        """
        st = self.st
        g = self.graph
        natural: list[_Term] = []
        returning: list[_Term] = []
        beyond = 0.0
        placed: list[tuple[int, float]] = []
        for column in self.found.columns:
            if column.kind != "end":
                continue
            glyphs = [self.found.glyphs[i] for i in column.glyphs]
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
            row = g.var(f"the row of end column {column.id}", st.grid)
            self._lead(row, runs, pins, symbol, "a lead's length past the line before it")
            natural.append((row, w / 2))
            if any(self._returns(run) for glyph in glyphs for run in self.out_of.get(glyph.id, [])):
                returning.append((row, w))
            placed.append((column.id, w))
            g.after(self.column[column.id], row, 0.0, "its row is too long for the end x")
            beyond = max(beyond, self._beyond(glyphs, w))
        # Each right rail past the first stands a line's gap left of the one before.
        lanes = max(self.lane.values(), default=0) + 1
        end_gap = max(st.end_inset, beyond + st.label_gap) + (lanes - 1) * st.line_gap
        self._need(
            self.ret,
            natural,
            lambda xs: _return_x(max(xs, default=0.0), end_gap, st),
            "the first zone line right of the widest row",
        )
        past = st.branch + (lanes - 1) * st.line_gap
        self._need(
            self.ret,
            returning,
            lambda xs: _grid(max(xs, default=0.0) + past, st),
            "right of each end column that a line leaves for the rail",
        )
        for column, w in placed:
            reason = "centred on the end x"
            g.after(self.column[column], self.ret, -end_gap - w / 2, reason)

    def _returns(self, run: Run) -> bool:
        """Say whether *run* ends on a right rail."""
        if not isinstance(run.end, LaneOf):
            return False
        return self.found.channels[self.found.nets[run.end.net].channel].kind == "returns"

    def _beyond(self, glyphs: list[Glyph], w: float) -> float:
        """Return how far right of the middle of an end column the texts right of it reach."""
        st = self.st
        first = glyphs[0]
        beyond = 0.0
        if first.kind == "arrow":
            for glyph in glyphs:
                for label in self.found.labels:
                    if label.kind == "beside" and label.glyph == glyph.id:
                        box = fonts.text_box(0, 0, label.text, "rail", style=st)
                        beyond = max(beyond, 2 * st.arrow + st.label_gap + box.w - w / 2)
            return beyond
        if first.kind != "part":
            return beyond
        full = self.width(first.id)
        right = full
        for run in self.out_of.get(first.id, []):
            if isinstance(run.end, PinOf):
                end = self.found.glyphs[run.end.glyph]
                # The terminal that ends a Return pin stands half a lead past the pin.
                at = _grid(full + st.lead / 2, st)
                for label in self.found.labels:
                    if label.kind == "beside" and label.glyph == end.id:
                        box = fonts.text_box(0, 0, label.text, "rail", style=st)
                        term = symbols.symbol("terminal", style=st).width
                        right = max(right, at + term + st.text_gap + box.w)
        return max(beyond, right - full / 2)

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
        var: int,
        runs: list[Run],
        pins: list[BuiltPinAt | None],
        symbol: str | None,
        reason: str,
        least: float | None = None,
    ) -> None:
        """Constrain *var*, where the next symbol or join starts, to a lead's length past *runs*.

        This is the one rule for the room that a lead leaves for its texts.
        The lead is at least *least* long, or `lead`. It is long enough for
        each line's wire number between the texts that the symbols at its two
        ends print beside it: a pin's name below the line, or a terminal's
        marking above it. A line that starts left of the others hops over
        their rails, so the room starts past the last hop. A line that passes
        the lanes where later rows drop has its room past those lanes.
        """
        st = self.st
        if not runs:
            self.graph.after(var, self.left_rail, 0.0, reason)
            return
        terms: list[_Term] = []
        sizes: list[int] = []
        rooms: list[float | None] = []
        for run, pin in zip(runs, pins, strict=True):
            passed = self.passes.get((run.start, run.track), ())
            group = [self._term(run.start), *(self._term(LaneOf(n)) for n in passed)]
            terms += group
            sizes.append(len(group))
            if run.open:
                rooms.append(None)
                continue
            name = self.names.get(pin.point if pin is not None and pin.point else run.point or "")
            number = fonts.text_width(name, "number", st) if name else 0
            near = _near(symbol, pin, st)
            rooms.append(
                number + 2 * max(near, self.name_width(run.start, run.track)) + 4 * st.text_gap
            )
        base = st.lead if least is None else least

        def rule(xs: list[float]) -> float:
            starts: list[float] = []
            k = 0
            for size in sizes:
                starts.append(max(xs[k : k + size]))
                k += size
            left = max(starts)
            need = base + (st.hop if any(x < left for x in starts) else 0)
            for room, x in zip(rooms, starts, strict=True):
                if room is not None:
                    need = max(need, room + (st.hop if x < left else 0))
            return left + need

        self._need(var, terms, rule, reason)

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

    def _passed(self, channel: Channel, anchor: RungAnchor) -> list[_Term]:
        """Return the lanes of drops, in other channels, that the lines from *anchor* reach or pass.

        A channel stands right of them. Two channels of drops can stand
        after one anchor, when a row and a row inside it end at one place.
        The walk makes the channel of the row inside first. It stands right
        of the other, and so does everything in that row, so that the drops
        of the outer row pass left of it all.
        """
        found: list[_Term] = []
        for n in sorted(self.reached.get(anchor, ())):
            other = self.found.nets[n].channel
            if other == channel.id or (channel.kind == "drops" and other < channel.id):
                continue
            found.append(self._term(LaneOf(n)))
        return found

    def _channel(self, channel: Channel) -> None:
        """Place lane 0 of a "drops" or a "split" channel.

        This is the one rule for where such a channel starts. Each anchor
        that the channel stands right of has a line that leaves it to the
        right. The lane stands past the rightmost place where that line is:
        the anchor itself, or the last lane of drops that the line reaches or
        passes. Past an anchor, the lane leaves the room that `drop_gap`
        gives. Past a lane of drops, it leaves `branch`.
        """
        st = self.st
        var = self.channel[channel.id]
        assert var is not None
        several = len(channel.after) > 1
        for anchor in channel.after:
            gap = self.drop_gap(anchor)
            if several:
                # The lanes of several lines stand apart, so the drop of the first
                # line does not meet the line below it at its anchor.
                gap = max(gap, st.branch)
            self._after(var, self._term(anchor), gap, "past the end that its lines leave")
            for term in self._passed(channel, anchor):
                self._after(var, term, st.branch, "past the drops that its lines pass")

    def _join(self, channel: Channel) -> None:
        """Place lane 0 of a "join" channel.

        The join leaves room for the wire numbers of the branches that reach
        it (`_lead`). It stands half a lead right of the end of every branch,
        so that the join and the line that leaves it are clear of a branch
        that the build keeps apart from it.
        """
        st = self.st
        var = self.channel[channel.id]
        assert var is not None
        runs = [r for net in channel.nets for r in self.into_net.get(net, [])]
        if runs:
            reason = "room for the wire numbers of its branches"
            self._lead(var, runs, [None] * len(runs), None, reason, st.lead / 2)
        for anchor in channel.after:
            self._after(var, self._term(anchor), st.lead / 2, "right of the end of every branch")

    def _rails(self, channel: Channel) -> None:
        """Place the rails of a block, and the parts that it starts from.

        Rails are a line's gap apart, or further apart when their labels need
        it. A block inside another starts a lead's length right of the lines
        that it starts from. Parts that start the block, such as terminals,
        end at one x, each on the block's lines from its own place among the
        sources. A rail right of such a part stands clear of the lanes where
        the part's lines drop.
        """
        st = self.st
        gap = st.line_gap
        base: _Term = (self.left_rail, 0.0)
        var = self.channel[channel.id]
        if var is not None:
            base = (var, 0.0)
            for anchor in channel.after:
                reason = "a lead's length past the lines that the block starts from"
                self._after(var, self._term(anchor), st.lead, reason)
                for term in self._passed(channel, anchor):
                    self._after(var, term, st.lead, reason)
        # What the next rail or part stands a line's gap right of.
        before: list[_Term] = []
        # The last rail with a label, and half the width of the label.
        edge: tuple[_Term, float] | None = None
        column: int | None = None
        for slot in channel.slots:
            if isinstance(slot, PinOf):
                glyph = self.found.glyphs[slot.glyph]
                if column is None:
                    column = self.column[glyph.column]
                    self._after(
                        column, base, self._line_of(glyph) * gap, "on its line of the block"
                    )
                    for term in before:
                        self._after(column, term, gap, "a line's gap right of the rail before it")
                before.append((column, 0.0))
                drops = self.drops_of.get(glyph.id)
                if drops is not None:
                    lines = self._line_of(glyph) + len(glyph.tracks) - 1
                    before.append(self._lane(drops, lines))
                continue
            net = self.found.nets[slot.net]
            rail = self.rail[net.id]
            self._after(rail, base, net.lane * gap, "on its line of the block")
            for term in before:
                self._after(
                    rail, term, gap, "a line's gap right of the rail or the drops before it"
                )
            text = self.rail_text.get(slot.net)
            half = fonts.text_width(text, "rail", st) / 2 if text else 0.0
            if edge is not None and text:
                room = edge[1] + st.label_gap + half
                self._need(
                    rail,
                    [edge[0]],
                    lambda xs, room=room: _grid(xs[0] + room, st),
                    "clear of the label of the rail before it",
                )
            before.append((rail, 0.0))
            if text:
                edge = ((rail, 0.0), half)

    def _line_of(self, glyph: Glyph) -> int:
        """Return the line of its block that a part that starts the block stands on first."""
        for band in self.found.bands:
            if band.kind == "column" and glyph.tracks[0] in band.tracks:
                return band.tracks.index(glyph.tracks[0])
        raise AssertionError(glyph)

    def _name(self, name: Name) -> None:
        """Place the start of a line at a name.

        No line reaches the name from the left. It stands clear of each end
        before it, by the room that a drop leaves there and at least
        `branch`. A spot is a place with nothing on it, so the name may
        stand on a spot.
        """
        st = self.st
        var = self.name[name.id]
        for anchor in name.after:
            if isinstance(anchor, Spot):
                self._after(var, self._term(anchor), 0.0, "on the lane where its branch starts")
            else:
                gap = max(self.drop_gap(anchor), st.branch)
                self._after(var, self._term(anchor), gap, "clear of the end before it")

    def _return_lanes(self) -> dict[int, int]:
        """Return the lane of each right rail, by its net: 0, and one more for each rail that overlaps.

        A rail that starts lower takes the first lane that no rail placed so
        far overlaps, so that two blocks one under the other share one lane,
        and a block inside another has a rail of its own left of the outer one.
        """
        lanes: dict[int, int] = {}
        for channel in self.found.channels:
            if channel.kind != "returns":
                continue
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
                lanes[net.id] = lane
        return lanes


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
    `_Xs._ends` moves the rail further right when a row is too long.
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
    """Lay out one sheet from its rung tree: ys from the tracks, then xs from the constraints."""
    found = rungs(built, sheet)
    ys = _tracks(found, style)
    return _draw(found, ys, _Xs(built, found, ys, style))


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
                    # The pin's point comes from the built project, not from the run that
                    # reaches it, so the board checks each line against the build.
                    side = glyph.ins if p.name == "in" else glyph.outs
                    board.pin((p.x, p.y), side[p.line] if p.line < len(side) else None)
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
