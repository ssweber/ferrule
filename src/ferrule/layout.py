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
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from ferrule import fonts, symbols
from ferrule.built import (
    BuiltBranches,
    BuiltEnd,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPoint,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRow,
    BuiltSheet,
)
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
    plans = []
    for sheet in built.sheets:
        first = _Layout(built, sheet, style)
        first.plan()
        second = _Layout(built, sheet, style, first.return_x(), first.end_gap())
        plans.append(second.plan())
    return Placements(tuple(plans))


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


@dataclass
class _Seg:
    """A piece of wire while the sheet is laid out.

    The layout can learn a piece's wire after it places the piece. The
    stub from a branch's end to the join of an `Or` gets the wire of the
    next pin, which the layout reaches only later. `WirePlace` describes
    the fields.
    """

    points: tuple[tuple[float, float], ...]
    wire: str | None
    point: str | None
    number: bool


@dataclass
class _Run:
    """The open end of a line, where the next wire starts.

    `pin` is the pin, or the rail's name, at the end, or None. `point` is
    the id of the point at the end. `pending` lists the pieces already
    placed from the end, such as a branch's stub to the join of an `Or`,
    whose wire is the next pin's. `branched` is True once a wire leaves
    (x, y) to the right, so that a line that drops from there meets at a
    dot. `open` is True for a line that no wire reaches. `name_width` is the width
    of the pin's name, which the part prints just right of x, under the
    line. `drop` is how far right of x a line may drop from the end: past
    the pin's name, or none at all after a terminal. None means `branch`.
    """

    x: float
    y: float
    pin: str | None
    point: str | None
    pending: list[_Seg] = field(default_factory=list)
    branched: bool = False
    open: bool = False
    name_width: float = 0
    drop: float | None = None


@dataclass
class _Ret:
    """The right rail of a block with `ret=`.

    `wire` is the id of a supply output's own wire, when `ret=` names a
    labelled supply output, or None.
    """

    x: float
    top: float
    point: str | None
    label: str
    wire: str | None
    taps: list[float] = field(default_factory=list)


class _Layout:
    """The state of one sheet while its rows are laid out."""

    def __init__(
        self,
        built: BuiltProject,
        sheet: BuiltSheet,
        style: Style,
        ret_x: float | None = None,
        end_gap: float | None = None,
    ) -> None:
        self.built = built
        self.sheet = sheet
        self.st = style
        self.points: dict[str, BuiltPoint] = {p.id: p for p in built.points}
        self.symbols = {(d.tag, p.name): p.symbol for d in built.devices for p in d.parts}
        self.cables = {c.tag for c in built.cables}
        self.strips = {s.tag for s in built.strips} | self.cables
        inner = style.margin + style.zone_band
        self.rail_x = inner + style.rail_inset
        self.max_ret = style.page_width - inner - style.right_inset
        self.ret_x = self.max_ret if ret_x is None else ret_x
        self.end_x = self.ret_x - (style.end_inset if end_gap is None else end_gap)
        self.next_y = inner + style.sheet_top
        # The lowest y that anything placed so far reaches, and how far a row prints
        # above its first line.
        self.floor = 0.0
        self.head = _head(style)
        # The y that the next line must take, set by a part that starts a block.
        self.hold: float | None = None
        # The y of the first line of the current block, once a part that starts it is placed.
        self.first_line: float | None = None
        # The middle of the end column that the rows need, and how far right of that
        # middle their labels reach.
        self.reach = 0.0
        self.beyond = 0.0
        # The rails of the last block, when it starts from rails only, by rail name. The
        # next block that starts from the same rails taps the same rails.
        self.bus: dict[str, _Run] | None = None
        self.segs: list[_Seg] = []
        self.parts: list[PartPlace] = []
        self.marks: list[MarkPlace] = []
        self.labels: list[LabelPlace] = []

    def return_x(self) -> float:
        """Return the x of the right rail that this pass's rows need.

        It is the first zone line at least `end_inset` right of the middle of
        the end column, clear of the labels right of it, and at least
        `least_return` of the way across the sheet. It is never further right
        than `right_inset` from the inner frame.
        """
        st = self.st
        least = max(self.reach + self.end_gap(), st.page_width * st.least_return)
        col_w = (st.page_width - 2 * st.margin) / st.zone_columns
        for i in range(1, st.zone_columns):
            x = st.margin + i * col_w
            if least <= x <= self.max_ret:
                return x
        return self.max_ret

    def end_gap(self) -> float:
        """Return how far left of the right rail the middle of the end column stands.

        It is `end_inset`, or more when the return terminals and their labels
        right of the column need it.
        """
        return max(self.st.end_inset, self.beyond + self.st.label_gap)

    def plan(self) -> SheetPlan:
        st = self.st
        rail = -fonts.text_box(0, 0, "", "rail", style=st).y + st.label_gap
        for block in self.sheet.blocks:
            # The block's rail names, and the arrow of a point that comes from another
            # sheet, go above its top.
            above = rail
            if any(isinstance(s, BuiltPointRef) for s in block.sources):
                above += 2 * st.arrow
            self.next_y = max(self.next_y, self.floor + st.block_gap + above)
            self._power(block, None, None)
        self._hops()
        wires = tuple(WirePlace(s.points, s.wire, s.point, s.number) for s in self.segs)
        return SheetPlan(
            self.sheet.number,
            self.sheet.title,
            tuple(self.parts),
            wires,
            tuple(self.marks),
            tuple(self.labels),
        )

    # ── Blocks and rows ────────────────────────────────────────────────

    def _power(self, power: BuiltPower, inherited: list[_Run] | None, ret: _Ret | None) -> None:
        top = self.next_y
        self.next_y = top + self.st.first_row
        feeds = self._sources(power, inherited, top)
        own = self._ret(power.ret, top) if power.ret is not None else None
        if power.comment:
            self._comment(power.comment, top)
        for item in power.body:
            self._child(item, feeds, own or ret)
        self.hold = None
        if own is not None:
            self._place_ret(own)

    def _sources(self, power: BuiltPower, inherited: list[_Run] | None, top: float) -> list[_Run]:
        """Return a run for each line that the block starts from, and label each rail.

        A block on the sheet's top level that starts from the same rails as
        the block before it taps the same rails. Each rail then runs down
        without a break, with a dot at each tap but the last.
        """
        st = self.st
        names = [s.name for s in power.sources if isinstance(s, BuiltRailRef)]
        bus = inherited is None and bool(names) and len(names) == len(power.sources)
        if bus and self.bus is not None and set(names) == set(self.bus):
            return [self.bus[name] for name in names]
        if inherited is None:
            self.bus = None
        feeds: list[_Run] = []
        # The x of the last new rail, and the right edge of its label.
        last: float | None = None
        edge: float | None = None
        # The x of the parts that start the block and are not supply outputs.
        column: float | None = None
        self.first_line = None
        # A group of terminals or cores starts one line from each of its places.
        sources = [
            place
            for source in power.sources
            for place in (source.places if isinstance(source, BuiltLines) else (source,))
        ]
        for source in sources:
            point = self._item_point(source)
            match = [f for f in inherited or [] if point is not None and f.point == point]
            if match:
                feeds.append(match[0])
                continue
            x = (max(f.x for f in inherited) if inherited else self.rail_x) + len(
                feeds
            ) * st.line_gap
            if inherited:
                x += st.lead
            text = self._source_label(source, point)
            if isinstance(source, BuiltPartRef) and text is None:
                # Parts that start the block, such as terminals, stand in one column, each
                # on the block's lines from its own place among the sources.
                if column is None:
                    column = x if last is None else max(x, last + st.line_gap)
                runs = self._source_part(source, column, len(feeds), len(power.body) > 1)
                feeds += runs
                last = max(last or column, *(r.x for r in runs))
                continue
            # Rails are a line's gap apart, or further apart when their labels need it.
            half = fonts.text_width(text, "rail", st) / 2 if text else 0.0
            if last is not None:
                x = max(x, last + st.line_gap)
            if edge is not None and text:
                x = max(x, self._snap(edge + st.label_gap + half))
            last = x
            if text:
                edge = x + half
            match source:
                case BuiltRailRef():
                    self._rail_label(x, top, source.name, point)
                    feeds.append(_Run(x, top, source.name, point))
                case BuiltPointRef():
                    self._rail_label(x, top, text or "", point, arrow=True)
                    feeds.append(_Run(x, top, None, point))
                case BuiltPartRef():
                    feeds.append(self._supply_rail(source, x, top))
                case _:
                    self._rail_label(x, top, "?", None)
                    feeds.append(_Run(x, top, None, None))
        if bus and len(set(names)) == len(names):
            self.bus = dict(zip(names, feeds, strict=True))
        return feeds

    def _source_label(self, source: BuiltItem, point: str | None) -> str | None:
        """Return the label over the rail of *source*, or None for a part placed at its top."""
        match source:
            case BuiltRailRef():
                return source.name
            case BuiltPointRef():
                return " ".join(t for t in (source.name, self._name(point)) if t)
            case BuiltPartRef():
                found = self._supply_output(source)
                return f"{source.device} / {found.name}" if found is not None else None
        return "?"

    def _supply_output(self, ref: BuiltPartRef) -> BuiltPoint | None:
        """Return the named rail that *ref* is on, or None.

        A supply's output has one pin on each line. A part with a pin on each
        side of a line, such as a fuse fed from a rail, is not a supply output,
        even when its first pin is on a rail.
        """
        first = ref.pins[0][0] if ref.pins and len(ref.pins[0]) == 1 else None
        point = self.points.get(first.point) if first and first.point else None
        if point is not None and point.origin == "rail" and point.name:
            return point
        return None

    def _supply_rail(self, ref: BuiltPartRef, x: float, top: float) -> _Run:
        """Return the run of a supply's output that starts a block, on a rail of its own.

        The rail is labelled with the supply and the output's name. The
        output's own wire is the short line at the top of the rail.
        """
        st = self.st
        point = self._supply_output(ref)
        assert point is not None, ref
        self._rail_label(x, top, f"{ref.device} / {point.name}", point.id)
        stub = top + st.branch
        self._seg(((x, top), (x, stub)), ref.pins[0][0].wire, point.id, number=False)
        return _Run(x, stub, point.name, point.id)

    def _source_part(self, ref: BuiltPartRef, x: float, line: int, spread: bool) -> list[_Run]:
        """Return the runs of a part that starts a block and is not a supply output.

        The part stands left of x, at the top of the block, such as a
        terminal or a thermocouple. Its first line is line number *line* of
        the block. When the block has several rows, each line steps right
        by its number of line gaps before the rows below drop from it, as
        the lines leaving a row do, so that no two lines drop along one x.
        """
        st = self.st
        gap = st.line_gap
        n = max(len(ref.pins), 1)
        if self.first_line is None:
            ys = self._alloc(line + n)[line:]
            self.first_line = ys[0] - line * gap
            self.hold = self.first_line
        else:
            ys = [self.first_line + (line + k) * gap for k in range(n)]
            self.next_y = max(self.next_y, ys[-1] + gap)
            self.floor = max(self.floor, ys[-1])
        symbol = self._symbol(ref)
        w = symbols.symbol(symbol, n, style=st).width
        self._place_part(ref, symbol, x - w, ys)
        runs = []
        for k, y in enumerate(ys):
            pin = ref.pins[k][-1] if k < len(ref.pins) and ref.pins[k] else None
            point = pin.point if pin else None
            # The part's text beside its pin, such as a terminal's marking, reaches over
            # the start of the lead.
            near = self._near(symbol, pin)
            start = x
            if spread:
                # A line drops a short way past the part, and past its pin's name, so
                # that the lines below cross the drop with a hop rather than end on it.
                drop = st.branch
                if symbol != "terminal":
                    drop = max(drop, st.pin_gap + near + st.text_gap)
                start = self._snap(x + drop) + (line + k) * gap
                if start != x:
                    self._seg(((x, y), (start, y)), None, point, number=False)
            run = _Run(start, y, pin.pin if pin else None, point)
            run.name_width = max(0.0, near - (start - x))
            runs.append(run)
        return runs

    def _ret(self, item: BuiltItem, top: float) -> _Ret:
        point = self._item_point(item)
        wire: str | None = None
        match item:
            case BuiltRailRef():
                label = item.name
            case BuiltPointRef():
                number = self._name(point)
                label = " ".join(t for t in (item.name, number) if t)
            case BuiltPartRef():
                pin = item.pins[0][0] if item.pins and item.pins[0] else None
                name = self._name(point)
                label = f"{item.device} / {name}" if name else item.text
                wire = pin.wire if pin is not None else None
            case _:
                label = "?"
        return _Ret(self.ret_x, top, point, label, wire)

    def _place_ret(self, ret: _Ret) -> None:
        if not ret.taps:
            return
        st = self.st
        bottom = max(ret.taps)
        self._rail_label(ret.x, ret.top, ret.label, ret.point)
        start = ret.top
        if ret.wire is not None:
            # A supply output's own wire: the short line at the top of the rail.
            start = ret.top + st.branch
            self._seg(((ret.x, ret.top), (ret.x, start)), ret.wire, ret.point, number=False)
        self._seg(((ret.x, start), (ret.x, bottom)), None, ret.point, number=False)
        for y in sorted(set(ret.taps)):
            if y != bottom:
                self.marks.append(MarkPlace("dot", ret.point, ret.x, y))

    def _child(
        self, item: BuiltPower | BuiltRow | BuiltEnd, feeds: list[_Run], ret: _Ret | None
    ) -> None:
        """Lay out *item* on lines of its own, below what is already placed, fed from *feeds*."""
        if isinstance(item, BuiltPower):
            self._power(item, feeds, ret)
            return
        n = self._lines(item)
        ys = self._alloc(n)
        runs = []
        for i, y in enumerate(ys):
            if i < len(feeds):
                runs.append(self._drop(feeds[i], y))
            else:
                runs.append(_Run(feeds[-1].x if feeds else self.rail_x, y, None, None, open=True))
        self._place(item, runs, ret)

    def _place(self, item: BuiltRow | BuiltEnd, runs: list[_Run], ret: _Ret | None) -> None:
        if isinstance(item, BuiltRow):
            self._row(item, runs, ret)
        else:
            self._end(item, runs, ret)

    def _row(self, row: BuiltRow, runs: list[_Run], ret: _Ret | None) -> None:
        st = self.st
        if row.comment:
            self._comment(row.comment, runs[0].y)
        for item in row.items:
            runs = self._item(item, runs)
        if not row.body:
            self._off_page(row, runs)
            return
        # A later body item drops from a short way past the end of the row, clear of
        # the last symbol and its pin's name. Each line drops at an x of its own, so that
        # the drops of a row of several lines do not overlap. A row of one line drops
        # from a terminal itself. On a row of several, that drop would meet the end of
        # the line below, so it too starts a short way past the end.
        bx = self._snap(max(st.branch if r.drop is None else r.drop for r in runs))
        if len(runs) > 1:
            bx = max(bx, st.branch)
        if len(row.body) > 1:
            # Several wires leave the end of the row, so the pieces placed before that
            # end, such as the stub of an `Or`'s branch, belong to the point only.
            for r in runs:
                r.pending = []
        feeds = [
            _Run(r.x + bx + i * st.line_gap, r.y, r.pin, r.point, open=r.open)
            for i, r in enumerate(runs)
        ]
        for k, child in enumerate(row.body):
            if k == 0 and not isinstance(child, BuiltPower):
                n = self._lines(child)
                first = list(runs)
                while len(first) < n:
                    last = first[-1]
                    first.append(_Run(last.x, last.y + st.line_gap, None, None, open=True))
                for f in feeds:
                    f.branched = True
                self._place(child, first, ret)
            else:
                self._child(child, feeds, ret)

    def _off_page(self, row: BuiltRow, runs: list[_Run]) -> None:
        """Place an arrow with the name and number of each point that `as` names on a row with no body."""
        st = self.st
        if not row.points:
            return
        half = st.symbols.width / 2
        natural = self._snap(self._lead(runs, [None] * len(runs)))
        self.reach = max(self.reach, natural + half)
        x = self._snap(max(natural, self.end_x - half))
        for i, run in enumerate(runs):
            ref = row.points[i] if i < len(row.points) else None
            point = ref.points[0] if ref and ref.points else run.point
            self._wire_to(run, x, None, point)
            self.marks.append(MarkPlace("to", point, x, run.y))
            text = " ".join(t for t in ((ref.name if ref else None), self._name(point)) if t)
            size = st.types["rail"].size
            label = self._label(
                text, "rail", point, x + 2 * st.arrow + st.label_gap, run.y + size / 3
            )
            self.beyond = max(self.beyond, label.x + label.w - (x + half))

    def _end(self, end: BuiltEnd, runs: list[_Run], ret: _Ret | None) -> None:
        st = self.st
        item = end.item
        symbol = "terminal" if isinstance(item, BuiltLines) else self._symbol(item)
        n = min(self._lines(end), len(runs))
        w = symbols.symbol(symbol, n, style=st).width
        ys = [r.y for r in runs[:n]]
        if isinstance(item, BuiltLines):
            firsts = [p.pins[0][0] if p.pins and p.pins[0] else None for p in item.places[:n]]
        else:
            firsts = [
                item.pins[i][0] if i < len(item.pins) and item.pins[i] else None for i in range(n)
            ]
        # The end goes in the end column, or further right when the row is too long for it.
        natural = self._snap(self._lead(runs[:n], firsts, symbol))
        self.reach = max(self.reach, natural + w / 2)
        x = self._snap(max(natural, self.end_x - w / 2))
        if end.comment:
            self._comment(end.comment, ys[0])
        if isinstance(item, BuiltLines):
            for i, place in enumerate(item.places[:n]):
                self._wire_to(runs[i], x, firsts[i])
                self._place_part(place, "terminal", x, [ys[i]])
            return
        for i in range(n):
            self._wire_to(runs[i], x, firsts[i])
        # Every Return pin of a load, once each, leaves on a line of its own. A load
        # with more Return pins than lines reaches down onto more lines for them.
        returns: dict[str, BuiltPinAt] = {}
        if end.kind == "load":
            for i in range(n):
                pins = item.pins[i] if i < len(item.pins) else ()
                for pin in pins[1:]:
                    returns.setdefault(pin.pin, pin)
        while len(ys) < len(returns):
            ys.append(ys[-1] + st.line_gap)
        if len(ys) > n:
            w = symbols.symbol(symbol, len(ys), style=st).width
            self.next_y = max(self.next_y, ys[-1] + st.line_gap)
        self._place_part(item, symbol, x, ys)
        right = x + w
        for j, pin in enumerate(returns.values()):
            right = max(right, self._return(pin, ((x + w, ys[j]),), ret))
        # How far right of the middle of the end column the return terminals and their
        # labels reach.
        self.beyond = max(self.beyond, right - (x + w / 2))

    def _return(
        self, pin: BuiltPinAt, start: tuple[tuple[float, float], ...], ret: _Ret | None
    ) -> float:
        """Place the wire from a load's Return pin to the right rail, or to a terminal of its own.

        *start* is the line from the pin up to the point where the wire turns
        right. Return the x where what this places ends, short of the rail.
        """
        st = self.st
        x, y = start[-1]
        if ret is not None and pin.point is not None and pin.point == ret.point:
            self._seg((*start, (ret.x, y)), pin.wire, pin.point, number=False)
            ret.taps.append(y)
            return x
        # A Return pin on another point ends at a terminal with the point's name (design §5).
        end = self._snap(x + st.lead / 2)
        self._seg((*start, (end, y)), pin.wire, pin.point, number=False)
        self.marks.append(MarkPlace("end", pin.point, end, y))
        w = symbols.symbol("terminal", style=st).width
        size = st.types["rail"].size
        name = self._name(pin.point) or "?"
        label = self._label(name, "rail", pin.point, end + w + st.text_gap, y + size / 3)
        return label.x + label.w

    def _item(self, item: BuiltItem, runs: list[_Run]) -> list[_Run]:
        """Place one item of a row's header after *runs*, and return the runs that leave it."""
        st = self.st
        match item:
            case BuiltPartRef():
                symbol = self._symbol(item)
                n = max(len(item.pins), 1)
                while len(runs) < n:
                    last = runs[-1]
                    runs = [*runs, _Run(last.x, last.y + st.line_gap, None, None, open=True)]
                box = symbols.entry(symbol).box
                lines = [item.pins[i] if i < len(item.pins) else () for i in range(n)]
                firsts = [pins[0] if pins else None for pins in lines]
                x = self._snap(self._lead(runs[:n], firsts, symbol))
                w = symbols.symbol(symbol, n, style=st).width
                ys = [r.y for r in runs[:n]]
                out = []
                for i, pins in enumerate(lines):
                    self._wire_to(runs[i], x, firsts[i])
                    last = pins[-1] if pins else None
                    run = _Run(
                        x + w,
                        ys[i],
                        last.pin if last else None,
                        (last.point if last else None) or runs[i].point,
                    )
                    if symbol == "terminal":
                        # A line drops from the terminal itself, where the dot then sits.
                        # The terminal's marking reaches over the start of the next lead.
                        run.drop = 0
                        run.name_width = self._near("terminal", firsts[i])
                    elif not box and last is not None and len(pins) > 1 and last.pin != pins[0].pin:
                        # The part prints the name of the pin that the line leaves from.
                        run.name_width = fonts.text_width(pin_name(last.pin), "pin", st)
                        run.drop = max(st.branch, st.pin_gap + run.name_width + st.text_gap)
                    out.append(run)
                self._place_part(item, symbol, x, ys)
                return out + runs[n:]
            case BuiltLines():
                # A group of terminals or cores stands in one column, one on each line.
                places = item.places[: len(runs)]
                firsts = [p.pins[0][0] if p.pins and p.pins[0] else None for p in places]
                x = self._snap(self._lead(runs[: len(places)], firsts, "terminal"))
                w = symbols.symbol("terminal", style=st).width
                out = list(runs)
                for i, place in enumerate(places):
                    run = runs[i]
                    self._wire_to(run, x, firsts[i])
                    self._place_part(place, "terminal", x, [run.y])
                    last = place.pins[0][-1] if place.pins and place.pins[0] else None
                    out[i] = _Run(
                        x + w,
                        run.y,
                        last.pin if last else None,
                        (last.point if last else None) or run.point,
                        drop=0,
                        name_width=self._near("terminal", firsts[i]),
                    )
                return out
            case BuiltBranches(kind="and"):
                for child in item.items:
                    runs = self._item(child, runs)
                return runs
            case BuiltBranches():
                return self._or(item, runs)
            case BuiltRailRef() | BuiltPointRef():
                # A rail or a point named inside a header: the line takes its name from here.
                point = self._item_point(item)
                run = runs[0]
                text = item.name or "?"
                label = self._label(
                    text, "number", point, run.x + st.text_gap, run.y - st.label_gap
                )
                pin = item.name if isinstance(item, BuiltRailRef) else None
                named = _Run(run.x, run.y, pin, point, pending=run.pending, name_width=label.w)
                return [named, *runs[1:]]
        return runs

    def _or(self, item: BuiltBranches, runs: list[_Run]) -> list[_Run]:
        """Place the branches of an `Or` one under another, between a split and a join.

        Each line of the `Or` has its own split and its own join, a line's
        gap apart, so that the upright lines of two lines do not overlap.
        A branch that starts at a rail or a point has no line from the
        split, and it goes below the others.
        The stub from the end of each branch to the join belongs to the wire
        that the build names for that end (`BuiltBranches.joins`). The stub
        of the branch that the line leaves from belongs to the wire of the
        next pin (`BuiltBranches.leaves`). So does the upright line from
        that branch's end up to the first branch's, where the line goes on.
        Any other stub, the splits and the other upright lines belong to
        their point only.
        """
        st = self.st
        n = _width(item)
        while len(runs) < n:
            last = runs[-1]
            runs = [*runs, _Run(last.x, last.y + st.line_gap, None, None, open=True)]
        heads = runs[:n]
        # The splits sit a short way past the part before them, and every branch starts
        # there. A split and the line to it are on the point only, because every branch's
        # first wire starts there.
        base = self._snap(max(r.x + (st.branch if r.drop is None else r.drop) for r in heads))
        splits = [
            _Run(base + i * st.line_gap, r.y, r.pin, r.point, open=r.open)
            for i, r in enumerate(heads)
        ]
        for run, split in zip(heads, splits, strict=True):
            if not run.open:
                self._seg(((run.x, run.y), (split.x, run.y)), None, run.point, number=False)
        # A branch that starts at a rail or a point is not joined to the split, so it goes
        # below the branches that are. `order` lists the branches in drawing order.
        order = sorted(range(len(item.items)), key=lambda k: _named_start(item.items[k]))
        ends: list[list[_Run]] = []
        for pos, k in enumerate(order):
            if pos == 0:
                starts = [_Run(s.x, s.y, s.pin, s.point, open=s.open) for s in splits]
                for split in splits:
                    split.branched = True
            elif _named_start(item.items[k]):
                ys = self._alloc(n)
                starts = [_Run(s.x, y, None, None) for s, y in zip(splits, ys, strict=True)]
            else:
                ys = self._alloc(n)
                starts = [self._drop(split, y) for split, y in zip(splits, ys, strict=True)]
            ends.append(self._item(item.items[k], starts)[:n])
        # The joins stand past the end of the longest branch, far enough that each stub
        # has room for its wire number clear of the text beside the branch's end.
        join = max(e.x for line in ends for e in line) + st.lead / 2
        for line in ends:
            for e in line:
                if not e.open:
                    name = self._name(e.point)
                    number = fonts.text_width(name, "number", st) if name else 0
                    join = max(join, e.x + number + 2 * e.name_width + 4 * st.text_gap)
        join = self._snap(join)
        out: list[_Run] = []
        for i in range(n):
            x = join + i * st.line_gap
            joins = item.joins[i] if i < len(item.joins) else ()
            leaves = item.leaves[i] if i < len(item.leaves) else None
            last = order.index(leaves) if leaves is not None else -1
            pending: list[_Seg] = []
            for pos, (k, line) in enumerate(zip(order, ends, strict=True)):
                e = line[i]
                if not e.open:
                    wire = joins[k] if k < len(joins) else None
                    seg = self._seg(((e.x, e.y), (x, e.y)), wire, e.point, number=True)
                    if wire is None and k == leaves:
                        pending += [*e.pending, seg]
                    else:
                        for s in e.pending:
                            s.wire = wire
                if pos:
                    above = ends[pos - 1][i]
                    seg = self._seg(((x, above.y), (x, e.y)), None, e.point, number=False)
                    self.marks.append(MarkPlace("dot", e.point, x, above.y))
                    # The line goes on from the first branch's place, so the upright line
                    # from the end that it leaves from up to there carries the leaving wire.
                    if pos <= last:
                        pending.append(seg)
            first = ends[0][i]
            closed = all(line[i].open for line in ends)
            out.append(_Run(x, first.y, None, first.point, pending=pending, open=closed))
        return out + runs[n:]

    # ── Pieces ─────────────────────────────────────────────────────────

    def _alloc(self, n: int) -> list[float]:
        """Return the ys of *n* new lines, below everything placed so far.

        The first line goes where what its row prints above it, such as a
        tag, clears the lowest thing placed so far by `row_clear`.
        """
        st = self.st
        top = self._snap(max(self.next_y, self.floor + st.row_clear + self.head))
        if self.hold is not None:
            # The first row of a block that starts from a part goes on the part's lines.
            top, self.hold = self.hold, None
        ys = [top + i * st.line_gap for i in range(n)]
        self.next_y = ys[-1] + st.line_gap
        self.floor = max(self.floor, ys[-1])
        return ys

    def _lead(
        self, runs: list[_Run], pins: list[BuiltPinAt | None], symbol: str | None = None
    ) -> float:
        """Return the x where the next symbol starts, a lead's length past the last of *runs*.

        The lead is long enough for each line's wire number between the texts
        that the symbols at its two ends print beside it: a pin's name below
        the line, or a terminal's marking above it. A line that starts left of
        the others hops over their rails, so the room starts past the last hop.
        """
        st = self.st
        left = max(r.x for r in runs)
        need = st.lead + (st.hop if any(r.x < left for r in runs) else 0)
        for run, pin in zip(runs, pins, strict=True):
            if run.open:
                continue
            name = self._name(pin.point if pin is not None and pin.point else run.point)
            number = fonts.text_width(name, "number", st) if name else 0
            near = self._near(symbol, pin)
            room = number + 2 * max(near, run.name_width) + 4 * st.text_gap
            need = max(need, room + (st.hop if run.x < left else 0))
        return left + need

    def _near(self, symbol: str | None, pin: BuiltPinAt | None) -> float:
        """Return how far the text that *symbol* prints for *pin* reaches over the lead beside it.

        A pin's name sits just past the end of the symbol. A terminal's
        marking is centred over the terminal, so only the part wider than the
        terminal reaches over a lead. A box prints its names inside.
        """
        st = self.st
        if pin is None or symbol is None:
            return 0.0
        if symbol == "terminal":
            marking = fonts.text_width(pin.pin.replace(":", "-"), "pin", st)
            return max(0.0, (marking - symbols.symbol("terminal", style=st).width) / 2)
        if symbols.entry(symbol).box:
            return 0.0
        return fonts.text_width(pin_name(pin.pin), "pin", st)

    def _drop(self, feed: _Run, y: float) -> _Run:
        """Return a run at y, with a line that drops from *feed* to it."""
        if y != feed.y and not feed.open:
            self._seg(((feed.x, feed.y), (feed.x, y)), None, feed.point, number=False)
            if feed.branched:
                self.marks.append(MarkPlace("dot", feed.point, feed.x, feed.y))
        feed.y = y
        feed.branched = True
        return _Run(feed.x, y, feed.pin, feed.point, open=feed.open)

    def _wire_to(
        self, run: _Run, x: float, pin: BuiltPinAt | None, point: str | None = None
    ) -> None:
        """Place the wire from *run* to x on the same line, ending at *pin*.

        The line, and the pieces that *run* has pending, belong to the wire
        that the built project names on *pin*.
        """
        if run.open:
            return
        wire = pin.wire if pin else None
        target = point or (pin.point if pin else None) or run.point
        for seg in run.pending:
            seg.wire = wire
        run.pending = []
        self._seg(((run.x, run.y), (x, run.y)), wire, target, number=True)

    def _seg(
        self,
        points: tuple[tuple[float, float], ...],
        wire: str | None,
        point: str | None,
        number: bool,
    ) -> _Seg:
        seg = _Seg(points, wire, point, number)
        self.segs.append(seg)
        self.floor = max(self.floor, *(y for _, y in points))
        return seg

    def _label(
        self, text: str, role: Font, point: str | None, x: float, y: float, anchor: Anchor = "start"
    ) -> Box:
        """Place a label with its baseline at y, and return the box that it covers."""
        self.labels.append(LabelPlace(text, role, point, x, y, anchor))
        box = fonts.text_box(x, y, text, role, anchor, self.st)
        self.floor = max(self.floor, box.y + box.h)
        return box

    def _rail_label(
        self, x: float, top: float, text: str, point: str | None, arrow: bool = False
    ) -> None:
        st = self.st
        y = top - st.label_gap
        if arrow:
            # A point that continues from another sheet: an arrow down onto its rail.
            self.marks.append(MarkPlace("from", point, x, top))
            y = top - 2 * st.arrow - st.label_gap
        self._label(text, "rail", point, x, y, "middle")

    def _comment(self, text: str, y: float) -> None:
        size = self.st.types["note"].size
        self._label(text, "note", None, self.ret_x + self.st.comment_inset, y + size / 3)

    def _hops(self) -> None:
        """Put a hop in each level line where it crosses an upright line, of any point.

        Two lines cross where each passes through the other. Where one ends
        on the other, they join, and the layout puts a dot there instead.
        """
        r = self.st.hop
        uprights = [
            (a[0], min(a[1], b[1]), max(a[1], b[1]), seg)
            for seg in self.segs
            for a, b in itertools.pairwise(seg.points)
            if a[0] == b[0] and a[1] != b[1]
        ]
        for seg in self.segs:
            points = [seg.points[0]]
            for (x1, y1), (x2, y2) in itertools.pairwise(seg.points):
                if y1 == y2 and x1 != x2:
                    lo, hi = min(x1, x2), max(x1, x2)
                    xs = {
                        x
                        for x, top, bottom, _ in uprights
                        if lo + r < x < hi - r and top < y1 < bottom
                    }
                    way = 1 if x2 > x1 else -1
                    for x in sorted(xs, reverse=way < 0):
                        points += _hop(x, y1, way, r)
                points.append((x2, y2))
            seg.points = tuple(points)

    def _snap(self, x: float) -> float:
        """Return *x* moved right onto the grid, so that the pins of a symbol placed there are on it."""
        grid = self.st.grid
        return math.ceil(round(x / grid, 9)) * grid

    def _place_part(self, ref: BuiltPartRef, symbol: str, x: float, ys: list[float]) -> None:
        """Place a part's symbol from x on the lines at *ys*, which are `line_gap` apart."""
        assert evenly_spaced(ys, self.st), ys
        st = self.st
        placed = symbols.place(symbols.symbol(symbol, len(ys), ref.nc, st), x, ys[0])
        box = placed.box
        self.floor = max(self.floor, box.y + box.h)
        for slot in placed.slots:
            text = fonts.text_box(slot.x, slot.y, "", slot.role, slot.anchor, st)
            bottom = text.y + text.h
            if slot.role == "description" and symbol in RATED:
                # A rating prints above the description.
                bottom += st.types["description"].size + st.text_gap
            self.floor = max(self.floor, bottom)
        if symbol == "terminal":
            # A terminal is named by the terminal itself, so that two terminals of one
            # bank are placed as two terminals.
            pin = ref.pins[0][0].pin if ref.pins and ref.pins[0] else ref.device
            kind = "core" if ref.device in self.cables else "terminal"
            self.parts.append(PartPlace(kind, pin, ref, symbol, x, tuple(ys), box))
            return
        self.parts.append(PartPlace("part", part_id(ref), ref, symbol, x, tuple(ys), box))

    # ── Lookups ────────────────────────────────────────────────────────

    def _symbol(self, ref: BuiltPartRef) -> str:
        if ref.device in self.strips or ref.part is None:
            return "terminal"
        return self.symbols.get((ref.device, ref.part), "box")

    def _item_point(self, item: BuiltItem | None) -> str | None:
        match item:
            case BuiltRailRef():
                for point in self.built.points:
                    if item.name in point.rails:
                        return point.id
                return None
            case BuiltPointRef():
                return item.points[0] if item.points else None
            case BuiltPartRef():
                return item.pins[0][0].point if item.pins and item.pins[0] else None
        return None

    def _name(self, point: str | None) -> str | None:
        found = self.points.get(point) if point is not None else None
        return found.name if found is not None else None

    def _lines(self, item: BuiltRow | BuiltEnd) -> int:
        if isinstance(item, BuiltEnd):
            return _width(item.item)
        n = max((_width(i) for i in item.items), default=1)
        if item.body and isinstance(item.body[0], BuiltEnd):
            n = max(n, _width(item.body[0].item))
        return n


def _named_start(item: BuiltItem | BuiltLines) -> bool:
    """Say whether *item* starts at a rail or a point, which the line before it does not reach."""
    match item:
        case BuiltRailRef() | BuiltPointRef():
            return True
        case BuiltBranches(kind="and"):
            return bool(item.items) and _named_start(item.items[0])
    return False


def _width(item: BuiltItem | BuiltLines) -> int:
    """Return the number of lines that *item* runs on."""
    match item:
        case BuiltPartRef():
            return max(len(item.pins), 1)
        case BuiltLines():
            return max(len(item.places), 1)
        case BuiltBranches():
            return max((_width(i) for i in item.items), default=1)
    return 1


def _head(style: Style) -> float:
    """Return how far above its first line a row prints: the top of the tallest symbol's tag."""
    ascent = -fonts.text_box(0, 0, "", "tag", style=style).y
    return max(
        ascent - slot.y
        for name in sorted(symbols.NAMES)
        for slot in symbols.symbol(name, style=style).slots
        if slot.role == "tag"
    )


def _hop(x: float, y: float, way: int, r: float) -> list[tuple[float, float]]:
    """Return the points of a hop of radius r over x, on a line at y that runs *way*, 1 or -1."""
    steps = 6
    return [
        (x - way * r * math.cos(math.pi * k / steps), y - r * math.sin(math.pi * k / steps))
        for k in range(steps + 1)
    ]
