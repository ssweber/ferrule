"""Find what each ladder sheet connects, before anything on it has a size or a place.

`rungs(built, sheet)` walks the power blocks of one sheet in source order
and returns `Rungs`. It reads only the built project, and it knows no sizes.
The layout then gives each track a y and each glyph and lane an x.

A ladder sheet is drawn on a grid of level and upright lines:

- A track is one level line of a row: each line of a row, of a branch of
  an `Or` and of a column of parts that starts a block has a track. A
  block's top is a track too, where its rails start.
- A band is the tracks that a block, a row or a branch takes, one for
  each line, `line_gap` apart.
- A glyph is a symbol on one or more tracks: a part, a terminal, a core,
  the arrow of a point that continues on another sheet, or the terminal
  that ends a Return pin.
- A net is an upright line of one point: a rail, a drop from a row to the
  rows below, the split or the join of an `Or`, or a right rail.
- A channel is an upright strip of the sheet that holds nets side by side,
  each on a lane of its own.
- A run is a level line on a track, from one anchor to the next: from a
  glyph's pin or a net's lane to the next glyph or lane.

Each run and each piece of a net names the wire that it draws, or None
when it draws only its point.

The walk follows the rules of design §5 "Drawing". These rules decide what
connects:

- A branch of an `Or` that starts at a rail or a point is never joined to
  the split. It starts at its name.
- A name that `as` gives to several points, such as the three lines of a
  breaker, is as wide as its points wherever it appears. A block that
  starts from it starts one rail for each point.
- Each body item of a row after the first, and a block that is the
  first, drops from a lane right of the row's end. A row that starts at a
  rail or a point gets no drop.
- The join of each line of an `Or` is on the point of the first branch
  that reaches the line. A branch that ends on another point, which the
  build reports as `line-count`, stops short of the join.
- Each block with `ret=` has a right rail of its own, in the sheet's
  channel of right rails.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Literal, TypedDict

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

# ── What the walk returns ─────────────────────────────────────────────


@dataclass(frozen=True)
class Band:
    """The tracks of a block, a column of parts, a row or a branch of an `Or`, one for each line.

    `kind` says how far below what is already placed the band goes:

    - "block": the one track where a block's rails start. A block on the
      sheet's top level goes `block_gap` below what is placed, with room
      above for its rail names. `nested` is True for a block inside
      another, which starts right below what is placed. `arrow` is True
      when the block starts from a point that comes from another sheet.
    - "column": the lines of the parts that a block starts from, such as
      terminals. They go where a row would.
    - "row" and "branch": the lines of a row or of a branch of an `Or`.

    `on` is the id of a column band whose tracks the band starts on, or
    None. The first row of a block that starts from parts goes on the
    parts' lines. Its first tracks are then the column band's tracks.
    """

    id: int
    kind: Literal["block", "column", "row", "branch"]
    tracks: tuple[int, ...]
    on: int | None = None
    nested: bool = False
    arrow: bool = False


@dataclass(frozen=True)
class Glyph:
    """A symbol on one or more tracks, one track for each of its lines.

    `kind` is one of these:

    - "part", "terminal" or "core": the symbol of `ref`, a part, a terminal
      of a strip, or a core of a cable.
    - "arrow": the arrow of a point that continues on another sheet.
    - "end": the terminal where a Return pin on a point other than the
      right rail's ends.

    `ref` is None for an arrow and an end. `point` is the point of an
    arrow or an end, or None. `column` is the id of the column that sets
    the glyph's x.

    `ins` holds the built point of the pin where each line enters the
    glyph, and `outs` the pin where each line leaves. None means the build
    left the pin on no point.
    """

    id: int
    kind: Literal["part", "terminal", "core", "arrow", "end"]
    ref: BuiltPartRef | None
    symbol: str
    tracks: tuple[int, ...]
    column: int
    point: str | None = None
    ins: tuple[str | None, ...] = ()
    outs: tuple[str | None, ...] = ()


@dataclass(frozen=True)
class Column:
    """Glyphs whose x is set by one rule.

    `kind` is one of these:

    - "lead": one glyph of a row, a lead's length past the line ends
      before it.
    - "group": the terminals or cores that a row names in parentheses, one
      on each line, at one x.
    - "sources": the parts that a block starts from and that are not
      supply outputs, such as terminals or a thermocouple. They end at one
      x, right of the rails before them.
    - "end": the glyphs where a row ends: a load, a sense, a feed, a group
      of terminals, or the arrows of points that continue on another
      sheet. Every end column of a sheet is centred on one x, unless its
      row is too long for that x.
    - "return": the terminal that ends a Return pin, half a lead past the
      pin.
    """

    id: int
    kind: Literal["lead", "group", "sources", "end", "return"]
    glyphs: tuple[int, ...]


@dataclass(frozen=True)
class PinOf:
    """The pin of glyph `glyph` on its line `line`, on its left side ("in") or its right ("out")."""

    glyph: int
    side: Literal["in", "out"]
    line: int


@dataclass(frozen=True)
class LaneOf:
    """The lane of net `net`. A run that starts or ends here joins the net."""

    net: int


@dataclass(frozen=True)
class Spot:
    """The x of lane `lane` of channel `channel`, where no net is.

    A branch of an `Or` that starts at a rail or a point starts here, at
    its name, with no line from the split. A line that no wire reaches
    starts here too. `channel` is None for the left rail of the sheet.
    """

    channel: int | None
    lane: int


Anchor = PinOf | LaneOf | Spot


@dataclass(frozen=True)
class Run:
    """A level line on track `track`, from the anchor `start` to the anchor `end`.

    `wire` is the `BuiltWire.id` of the wire that the run draws, or None.
    `point` is the id of its point, or None. `number` is True when the
    wire's number goes over the run. `open` is True for a line that no wire
    reaches, such as a line of a part that the row before it does not
    bring. An open run is not drawn. Its anchors still count where the
    layout measures the leads.
    """

    id: int
    track: int
    start: Anchor
    end: Anchor
    wire: str | None
    point: str | None
    number: bool
    open: bool = False


@dataclass(frozen=True)
class Piece:
    """The stretch of a net from track `top` down to track `bottom`, and the wire that it draws, or None."""

    top: int
    bottom: int
    wire: str | None
    point: str | None


@dataclass(frozen=True)
class Tap:
    """Where a level line meets a net.

    `side` is "right" for a run that leaves the net to the right, "left"
    for a run that ends at the net, and "through" for a run that passes
    the net's lane, where the net starts and drops.
    """

    track: int
    side: Literal["left", "right", "through"]


@dataclass(frozen=True)
class Net:
    """An upright line of one point, on a lane of its own in channel `channel`.

    `top` is the track of the block where a rail starts, or None for a net
    that starts at its first tap. `supply` is True for the rail of a supply
    output, which starts with a short line of the output's own wire. `head`
    is the id of that wire, or None. `arrow` is True for the rail of a
    point that comes from another sheet.

    `lane` is the net's lane in its channel. In a "rails" channel it is the
    line of the block that the rail starts. In a "drops", "split" or "join"
    channel it is the net's line. `pieces` lists the stretches between its
    taps, from top to bottom.
    """

    id: int
    point: str | None
    channel: int
    lane: int
    top: int | None
    head: str | None
    supply: bool
    arrow: bool
    taps: tuple[Tap, ...]
    pieces: tuple[Piece, ...]


@dataclass(frozen=True)
class Channel:
    """An upright strip of the sheet that holds nets side by side.

    `kind` is one of these:

    - "rails": the rails that a block starts from. A block can start from
      parts too, such as terminals, which stand between its rails.
      `slots` lists the rails and those parts in the order of the block's
      sources.
    - "drops": the lines that drop from the end of a row, or from the
      parts that start a block, to the rows below. Lane i is line i.
    - "split" and "join": where the branches of an `Or` split and join.
      Lane i is line i.
    - "returns": the right rails of the sheet. The layout gives two of
      them one lane when they do not overlap.

    `after` lists the anchors that the channel stands right of.
    """

    id: int
    kind: Literal["rails", "drops", "split", "join", "returns"]
    after: tuple[Anchor, ...]
    nets: tuple[int, ...]
    slots: tuple[LaneOf | PinOf, ...] = ()


@dataclass(frozen=True)
class Label:
    """A text that the sheet prints, placed from what it names.

    `kind` is one of these:

    - "rail": over the top of net `net`, such as a rail's name.
    - "name": the name of a rail or a point in a row, just right of the
      anchor `at` on track `track`.
    - "beside": right of glyph `glyph`, an arrow or an end terminal.
    - "comment": a note right of the right rail, on track `track`.
    """

    id: int
    kind: Literal["rail", "name", "beside", "comment"]
    text: str
    point: str | None
    track: int | None = None
    net: int | None = None
    glyph: int | None = None
    at: Anchor | None = None


Step = tuple[Literal["band", "glyph", "label", "net", "run", "piece"], int]


@dataclass(frozen=True)
class Rungs:
    """What one ladder sheet connects, by tracks, glyphs, nets, runs and labels.

    `steps` lists the bands, glyphs, labels, runs, the rails of supplies
    ("net") and the pieces of nets in the order that the walk made them. A
    piece's step names its net: the k-th step of a net is its k-th piece.
    The layout gives the tracks their ys in that order, so that a band goes
    below everything before it, and draws the lines in that order.
    """

    number: int
    title: str | None
    tracks: int
    bands: tuple[Band, ...]
    glyphs: tuple[Glyph, ...]
    columns: tuple[Column, ...]
    channels: tuple[Channel, ...]
    nets: tuple[Net, ...]
    runs: tuple[Run, ...]
    labels: tuple[Label, ...]
    steps: tuple[Step, ...]


def rungs(built: BuiltProject, sheet: BuiltSheet) -> Rungs:
    """Return what *sheet* of *built* connects, in source order."""
    return _Walk(built, sheet).walk()


# ── The walk ──────────────────────────────────────────────────────────


@dataclass
class _RunB:
    """A run while the walk builds it. `Run` describes the fields."""

    track: int
    start: Anchor
    end: Anchor
    wire: str | None
    point: str | None
    number: bool
    open: bool = False


@dataclass
class _PieceB:
    """A piece of a net while the walk builds it. `Piece` describes the fields."""

    top: int
    bottom: int
    wire: str | None
    point: str | None


@dataclass
class _NetB:
    """A net while the walk builds it. `Net` describes the fields.

    `last` is the track of its lowest tap so far, where the next piece starts.
    """

    point: str | None
    channel: int
    lane: int
    top: int | None
    head: str | None = None
    supply: bool = False
    arrow: bool = False
    through: list[int] = field(default_factory=list)
    pieces: list[_PieceB] = field(default_factory=list)
    last: int | None = None


@dataclass
class _ChannelB:
    """A channel while the walk builds it. `Channel` describes the fields."""

    kind: Literal["rails", "drops", "split", "join", "returns"]
    after: tuple[Anchor, ...]
    nets: list[int] = field(default_factory=list)
    slots: list[LaneOf | PinOf] = field(default_factory=list)


@dataclass
class _Drops:
    """The drops channel of a row's end, or of the parts that start a block, made when first needed."""

    after: tuple[Anchor, ...]
    channel: int | None = None


@dataclass
class _Choice:
    """Stretches of a join that carry a wire only if the line goes on with that wire.

    An `Or` inside a branch of another does not know which of its branches
    its line leaves from, because the outer `Or` names that wire. `options`
    lists, for each branch, its wire and the stretches of the join from its
    end up to the first branch. When the line goes on with one of those
    wires, those stretches carry it.
    """

    options: list[tuple[str, list[_PieceB]]]


@dataclass
class _End:
    """The open end of a line, where the next run starts.

    `pin` is the pin, or the rail's name, at the end, or None. `point` is the
    id of the point at the end. `pending` lists the runs and pieces, already
    made from this end, that take the wire of the next pin, such as a
    branch's stub to the join of an `Or`. `open` is True for a line that no
    wire reaches.
    `name` is the id of the label of a rail or a point just right of the
    anchor, or None.

    A later row drops from an end through a net. `net` is that net, once
    there is one. `drops` is the channel that the net goes in when the end
    is not a lane, and `lane` is the net's lane there.
    """

    anchor: Anchor
    track: int
    pin: str | None
    point: str | None
    open: bool = False
    pending: list[_RunB | _PieceB | _Choice] = field(default_factory=list)
    name: int | None = None
    net: int | None = None
    drops: _Drops | None = None
    lane: int = 0


@dataclass
class _Ret:
    """The right rail of a block with `ret=`, made when the first Return pin reaches it."""

    top: int
    point: str | None
    label: str
    head: str | None
    net: int | None = None


class _Walk:
    """The state of one sheet while its blocks are walked."""

    def __init__(self, built: BuiltProject, sheet: BuiltSheet) -> None:
        self.built = built
        self.sheet = sheet
        self.points: dict[str, BuiltPoint] = {p.id: p for p in built.points}
        self.symbols = {(d.tag, p.name): p.symbol for d in built.devices for p in d.parts}
        self.cables = {c.tag for c in built.cables}
        self.strips = {s.tag for s in built.strips} | self.cables
        self.ntracks = 0
        # The latest band that holds each track, and that band's tracks.
        self.band_of: dict[int, list[int]] = {}
        self.bands: list[Band] = []
        # The tracks of each band, which `_next` can add to.
        self.band_tracks: list[list[int]] = []
        self.glyphs: list[Glyph] = []
        self.columns: list[Column] = []
        self.channels: list[_ChannelB] = []
        self.nets: list[_NetB] = []
        self.runs: list[_RunB] = []
        self.labels: list[Label] = []
        self.steps: list[Step] = []
        # The (anchor, track) of each line end that a run leaves to the right.
        self.leaving: set[tuple[Anchor, int]] = set()
        # The rails of the last block, when it starts from rails only, by rail name. The
        # next block that starts from the same rails taps the same rails.
        self.bus: dict[str, _End] | None = None
        self.returns = self._channel("returns", ())

    def walk(self) -> Rungs:
        for block in self.sheet.blocks:
            self._power(block, None, None)
        return self._freeze()

    # ── Blocks ────────────────────────────────────────────────────────

    def _power(
        self,
        power: BuiltPower,
        inherited: list[_End] | None,
        ret: _Ret | None,
        on: int | None = None,
    ) -> None:
        """Walk a block, below what is already placed, fed from *inherited* or from its sources.

        *on* is the id of a column band that the block's top goes on, or
        None. The top is where the block's right rail starts, so it must not
        stand below the block's first row. A block that starts from parts of
        its own puts its first row on the parts' band.
        """
        arrow = any(isinstance(s, BuiltPointRef) for s in power.sources)
        nested = inherited is not None
        top = self._band("block", 1, nested=nested, arrow=arrow, on=on)[0]
        feeds, on = self._sources(power, inherited, top)
        own = self._ret(power.ret, top) if power.ret is not None else None
        if power.comment:
            self._label("comment", power.comment, None, track=top)
        for k, item in enumerate(power.body):
            self._child(item, feeds, own or ret, on if k == 0 else None)
        if own is not None and own.net is not None:
            self._label("rail", own.label, own.point, net=own.net)

    def _sources(
        self, power: BuiltPower, inherited: list[_End] | None, top: int
    ) -> tuple[list[_End], int | None]:
        """Return an end for each line that the block starts from, and label each rail.

        A block on the sheet's top level that starts from the same rails as
        the block before it taps the same rails. The second value is the id
        of the band of the parts that start the block, or None.
        """
        names = [s.name for s in power.sources if isinstance(s, BuiltRailRef)]
        bus = inherited is None and bool(names) and len(names) == len(power.sources)
        if bus and self.bus is not None and set(names) == set(self.bus):
            return [self.bus[name] for name in names], None
        if inherited is None:
            self.bus = None
        # A group of terminals or cores starts one line from each of its places, and a
        # name that stands for several points starts one line for each point.
        sources: list[BuiltItem] = []
        for source in power.sources:
            match source:
                case BuiltLines():
                    sources += source.places
                case BuiltPointRef() if len(source.points) > 1:
                    sources += [BuiltPointRef(source.name, (p,)) for p in source.points]
                case _:
                    sources.append(source)
        rails = self._channel("rails", tuple(f.anchor for f in inherited or ()))
        # The lines that the parts that start the block take, up to the last such part.
        lines = column = 0
        for source in sources:
            point = self._item_point(source)
            n = 1
            if isinstance(source, BuiltPartRef) and self._source_label(source, point) is None:
                if not any(point is not None and f.point == point for f in inherited or ()):
                    n = max(len(source.pins), 1)
                    column = lines + n
            lines += n
        # The parts stand in one column, and later rows drop from them through the
        # channel after it.
        parts = self._column("sources") if column else None
        after = _Drops(())
        # The band of the parts, made when the first part is placed.
        band: list[int] = []
        feeds: list[_End] = []
        for source in sources:
            point = self._item_point(source)
            match = [f for f in inherited or [] if point is not None and f.point == point]
            if match:
                feeds.append(match[0])
                continue
            text = self._source_label(source, point)
            if isinstance(source, BuiltPartRef) and text is None:
                assert parts is not None
                feeds += self._source_part(source, len(feeds), column, rails, parts, after, band)
                continue
            net = self._net(point, rails, top, lane=len(feeds))
            self.channels[rails].slots.append(LaneOf(net))
            pin = None
            match source:
                case BuiltRailRef():
                    pin = source.name
                case BuiltPointRef():
                    self.nets[net].arrow = True
                case BuiltPartRef():
                    found = self._supply_output(source)
                    assert found is not None, source
                    # A supply output's own wire is the short line at the top of its rail.
                    self.nets[net].head = source.pins[0][0].wire
                    self.nets[net].supply = True
                    self.steps.append(("net", net))
                    pin = found.name
            self._label("rail", text if text is not None else "?", point, net=net)
            feeds.append(_End(LaneOf(net), top, pin, point, net=net))
        after.after = tuple(f.anchor for f in feeds if isinstance(f.anchor, PinOf))
        if bus and len(set(names)) == len(names):
            self.bus = dict(zip(names, feeds, strict=True))
        return feeds, (band[0] if band else None)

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

    def _source_part(
        self,
        ref: BuiltPartRef,
        line: int,
        lines: int,
        rails: int,
        column: int,
        after: _Drops,
        band: list[int],
    ) -> list[_End]:
        """Return the ends of a part that starts a block and is not a supply output.

        The part stands at the top of the block, such as a terminal or a
        thermocouple, on lines *line* onward of the block's *lines* lines
        of parts. A later row drops from each of its lines through a lane
        of its own in the channel after the column.
        """
        n = max(len(ref.pins), 1)
        if not band:
            self._band("column", lines)
            band.append(self.bands[-1].id)
        tracks = self.band_tracks[band[0]][line : line + n]
        glyph = self._glyph(
            self._kind(ref), ref, self._symbol(ref), tracks, column, **_pins(ref, n)
        )
        self.channels[rails].slots.append(PinOf(glyph, "out", 0))
        ends = []
        for k, track in enumerate(tracks):
            pin = ref.pins[k][-1] if k < len(ref.pins) and ref.pins[k] else None
            point = pin.point if pin else None
            ends.append(
                _End(
                    PinOf(glyph, "out", k),
                    track,
                    pin.pin if pin else None,
                    point,
                    drops=after,
                    lane=line + k,
                )
            )
        return ends

    def _ret(self, item: BuiltItem, top: int) -> _Ret:
        point = self._item_point(item)
        head: str | None = None
        match item:
            case BuiltRailRef():
                label = item.name
            case BuiltPointRef():
                label = " ".join(t for t in (item.name, self._name(point)) if t)
            case BuiltPartRef():
                pin = item.pins[0][0] if item.pins and item.pins[0] else None
                name = self._name(point)
                label = f"{item.device} / {name}" if name else item.text
                head = pin.wire if pin is not None else None
            case _:
                label = "?"
        return _Ret(top, point, label, head)

    # ── Rows ──────────────────────────────────────────────────────────

    def _child(
        self,
        item: BuiltPower | BuiltRow | BuiltEnd,
        feeds: list[_End],
        ret: _Ret | None,
        on: int | None = None,
    ) -> None:
        """Walk *item* on lines of its own, below what is already placed, fed from *feeds*.

        *on* is the id of a column band that the item's first row goes on, or None.
        """
        if isinstance(item, BuiltPower):
            self._power(item, feeds, ret, on)
            return
        tracks = self._band("row", _span(item), on=on)
        # A row that starts at a rail or a point, such as an `Or` of names, is not
        # reached from the lines above it, so nothing drops to it.
        named = isinstance(item, BuiltRow) and bool(item.items) and _named_start(item.items[0])
        ends = []
        for i, track in enumerate(tracks):
            if i < len(feeds) and not named:
                ends.append(self._drop(feeds[i], track))
            else:
                anchor = feeds[-1].anchor if feeds else Spot(None, 0)
                ends.append(_End(anchor, track, None, None, open=True))
        self._place(item, ends, ret)

    def _place(self, item: BuiltRow | BuiltEnd, ends: list[_End], ret: _Ret | None) -> None:
        if isinstance(item, BuiltRow):
            self._row(item, ends, ret)
        else:
            self._end(item, ends, ret)

    def _row(self, row: BuiltRow, ends: list[_End], ret: _Ret | None) -> None:
        if row.comment:
            self._label("comment", row.comment, None, track=ends[0].track)
        for item in row.items:
            ends = self._item(item, ends)
        if not row.body:
            self._off_page(row, ends)
            return
        if len(row.body) > 1:
            # Several wires leave the end of the row, so the runs and pieces made before
            # that end, such as the stub of an `Or`'s branch, belong to the point only.
            for e in ends:
                self._settle(e, None)
        # A later body item drops from a lane in the channel after the row's end. Each
        # line has a lane of its own, so that the drops of a row of several lines do not
        # overlap.
        drops = _Drops(tuple(e.anchor for e in ends))
        feeds = [
            _End(e.anchor, e.track, e.pin, e.point, open=e.open, drops=drops, lane=i)
            for i, e in enumerate(ends)
        ]
        for k, child in enumerate(row.body):
            if k == 0 and not isinstance(child, BuiltPower):
                first = list(ends)
                while len(first) < _lines(child):
                    last = first[-1]
                    first.append(_End(last.anchor, self._next(last.track), None, None, open=True))
                self._place(child, first, ret)
            else:
                self._child(child, feeds, ret)

    def _off_page(self, row: BuiltRow, ends: list[_End]) -> None:
        """End each line at an arrow with the name and number of the point that `as` names."""
        if not row.points:
            return
        column = self._column("end")
        # A name of several points names one line for each point.
        named = [(ref.name, p) for ref in row.points for p in ref.points or (None,)]
        for i, end in enumerate(ends):
            name, point = named[i] if i < len(named) else (None, None)
            if i >= len(named):
                point = end.point
            glyph = self._glyph("arrow", None, "arrow", [end.track], column, point, ins=(point,))
            self._connect(end, PinOf(glyph, "in", 0), point, None)
            text = " ".join(t for t in (name, self._name(point)) if t)
            self._label("beside", text, point, glyph=glyph)

    def _end(self, end: BuiltEnd, ends: list[_End], ret: _Ret | None) -> None:
        item = end.item
        n = min(_width(item), len(ends))
        if end.comment:
            self._label("comment", end.comment, None, track=ends[0].track)
        column = self._column("end")
        if isinstance(item, BuiltLines):
            for i, place in enumerate(item.places[:n]):
                first = place.pins[0][0] if place.pins and place.pins[0] else None
                glyph = self._glyph(
                    self._kind(place), place, "terminal", [ends[i].track], column, **_pins(place, 1)
                )
                self._run_to(ends[i], PinOf(glyph, "in", 0), first)
            return
        symbol = self._symbol(item)
        firsts = [
            item.pins[i][0] if i < len(item.pins) and item.pins[i] else None for i in range(n)
        ]
        # Every Return pin of a load, once each, leaves on a line of its own. A load
        # with more Return pins than lines reaches down onto more lines for them.
        returns: dict[str, BuiltPinAt] = {}
        if end.kind == "load":
            for i in range(n):
                pins = item.pins[i] if i < len(item.pins) else ()
                for pin in pins[1:]:
                    returns.setdefault(pin.pin, pin)
        tracks = [e.track for e in ends[:n]]
        while len(tracks) < len(returns):
            tracks.append(self._next(tracks[-1]))
        glyph = self._glyph(
            self._kind(item),
            item,
            symbol,
            tracks,
            column,
            ins=tuple(f.point if f else None for f in firsts),
            outs=tuple(pin.point for pin in returns.values())
            if end.kind == "load"
            else _pins(item, n)["outs"],
        )
        for i in range(n):
            self._run_to(ends[i], PinOf(glyph, "in", i), firsts[i])
        for j, pin in enumerate(returns.values()):
            self._return(pin, glyph, j, tracks[j], ret)

    def _return(self, pin: BuiltPinAt, glyph: int, line: int, track: int, ret: _Ret | None) -> None:
        """Make the run from a load's Return pin to the right rail, or to a terminal of its own."""
        start = PinOf(glyph, "out", line)
        if ret is not None and pin.point is not None and pin.point == ret.point:
            if ret.net is None:
                ret.net = self._net(ret.point, self.returns, ret.top)
                self.nets[ret.net].head = ret.head
                self.nets[ret.net].supply = ret.head is not None
            net = ret.net
            self._run(track, start, LaneOf(net), pin.wire, pin.point, number=False)
            self._tap(net, track)
            return
        # A Return pin on another point ends at a terminal with the point's name (design §5).
        column = self._column("return")
        end = self._glyph("end", None, "terminal", [track], column, pin.point, ins=(pin.point,))
        self._run(
            track,
            start,
            PinOf(end, "in", 0),
            pin.wire,
            pin.point,
            number=False,
            open=pin.point is None,
        )
        self._label("beside", self._name(pin.point) or "?", pin.point, glyph=end)

    def _item(self, item: BuiltItem, ends: list[_End]) -> list[_End]:
        """Walk one item of a row's header after *ends*, and return the ends that leave it."""
        match item:
            case BuiltPartRef():
                n = max(len(item.pins), 1)
                ends = self._widen(ends, n)
                lines = [item.pins[i] if i < len(item.pins) else () for i in range(n)]
                column = self._column("lead")
                glyph = self._glyph(
                    self._kind(item),
                    item,
                    self._symbol(item),
                    [e.track for e in ends[:n]],
                    column,
                    **_pins(item, n),
                )
                out = []
                for i, pins in enumerate(lines):
                    first = pins[0] if pins else None
                    self._run_to(ends[i], PinOf(glyph, "in", i), first)
                    last = pins[-1] if pins else None
                    point = last.point if last else None
                    out.append(
                        _End(
                            PinOf(glyph, "out", i), ends[i].track, last.pin if last else None, point
                        )
                    )
                return out + ends[n:]
            case BuiltLines():
                # A group of terminals or cores stands in one column, one on each line.
                places = item.places[: len(ends)]
                column = self._column("group")
                out = list(ends)
                for i, place in enumerate(places):
                    end = ends[i]
                    first = place.pins[0][0] if place.pins and place.pins[0] else None
                    glyph = self._glyph(
                        self._kind(place), place, "terminal", [end.track], column, **_pins(place, 1)
                    )
                    self._run_to(end, PinOf(glyph, "in", 0), first)
                    last = place.pins[0][-1] if place.pins and place.pins[0] else None
                    point = last.point if last else None
                    out[i] = _End(
                        PinOf(glyph, "out", 0), end.track, last.pin if last else None, point
                    )
                return out
            case BuiltBranches(kind="and"):
                for child in item.items:
                    ends = self._item(child, ends)
                return ends
            case BuiltBranches():
                return self._or(item, ends)
            case BuiltRailRef() | BuiltPointRef():
                # A rail or a point named inside a header: the line takes its name from
                # here. A name of several points names one line for each point.
                if isinstance(item, BuiltPointRef):
                    points: list[str | None] = list(item.points) or [None]
                else:
                    points = [self._item_point(item)]
                ends = self._widen(ends, len(points))
                pin = item.name if isinstance(item, BuiltRailRef) else None
                out = list(ends)
                for i, point in enumerate(points):
                    end = ends[i]
                    if not isinstance(end.anchor, Spot) and not (
                        end.point is not None and end.point == point and not end.open
                    ):
                        # The built project has this line on another point than the name's,
                        # or on none. The name starts a line of its own after the end before
                        # it, and no line joins the two.
                        self._settle(end, None)
                        apart = self._channel("split", (end.anchor,))
                        end = _End(Spot(apart, 0), end.track, None, None)
                    label = self._label(
                        "name", item.name or "?", point, track=end.track, at=end.anchor
                    )
                    out[i] = _End(
                        end.anchor, end.track, pin, point, pending=end.pending, name=label
                    )
                return out
        return ends

    def _or(self, item: BuiltBranches, ends: list[_End]) -> list[_End]:
        """Walk the branches of an `Or` one under another, between a split and a join.

        Each line of the `Or` has its own split and its own join, on lanes a
        line's gap apart. A branch that starts at a rail or a point is not
        joined to the split, so it goes below the others. It starts at its
        name. When every branch starts at a rail or a point, the first goes
        on the lines of the row and no line reaches it from the row.

        The stub from the end of each branch to the join belongs to the wire
        that the build names for that end (`BuiltBranches.joins`). The stub
        of the branch that the line leaves from belongs to the wire of the
        next pin (`BuiltBranches.leaves`). So does the stretch of the join
        from that branch's end up to the first branch's, where the line goes
        on. Any other stub, the splits and the other stretches of the join
        belong to their point only.
        """
        n = _width(item)
        ends = self._widen(ends, n)
        heads = ends[:n]
        split = self._channel("split", tuple(h.anchor for h in heads))
        order = sorted(range(len(item.items)), key=lambda k: _named_start(item.items[k]))
        joined = not _named_start(item.items[order[0]])
        splits: list[_End] = []
        for i, head in enumerate(heads):
            self._settle(head, None)
            if head.open or head.point is None or not joined:
                splits.append(_End(Spot(split, i), head.track, head.pin, None, open=True))
                continue
            net = self._net(head.point, split, None, lane=i)
            self._run(head.track, head.anchor, LaneOf(net), None, head.point, number=False)
            self.leaving.add((head.anchor, head.track))
            self._tap(net, head.track)
            splits.append(_End(LaneOf(net), head.track, head.pin, head.point, net=net))
        branch_ends: list[list[_End]] = []
        for pos, k in enumerate(order):
            if pos == 0 and joined:
                starts = [_End(s.anchor, s.track, s.pin, s.point, open=s.open) for s in splits]
            elif pos == 0:
                starts = [_End(Spot(split, i), h.track, None, None) for i, h in enumerate(heads)]
            elif _named_start(item.items[k]):
                tracks = self._band("branch", n)
                starts = [_End(Spot(split, i), t, None, None) for i, t in enumerate(tracks)]
            else:
                tracks = self._band("branch", n)
                starts = [self._drop(s, t) for s, t in zip(splits, tracks, strict=True)]
            branch_ends.append(self._item(item.items[k], starts)[:n])
        join = self._channel("join", tuple(e.anchor for line in branch_ends for e in line))
        out: list[_End] = []
        for i in range(n):
            joins = item.joins[i] if i < len(item.joins) else ()
            leaves = item.leaves[i] if i < len(item.leaves) else None
            last = order.index(leaves) if leaves is not None else -1
            first = branch_ends[0][i]
            # The join is on the point of the end that the build says the line leaves from.
            # When the build names none, it is on the point of the first branch in the
            # file that has one. The stub of a branch on another point, or on none,
            # stops short of the join: the build keeps the two apart and reports it.
            by_source = sorted(zip(order, branch_ends, strict=True), key=lambda pair: pair[0])
            if leaves is not None:
                point = branch_ends[order.index(leaves)][i].point
            else:
                point = next(
                    (
                        line[i].point
                        for _, line in by_source
                        if not line[i].open and line[i].point is not None
                    ),
                    None,
                )
            net = self._net(point, join, None, lane=i)
            pending: list[_RunB | _PieceB | _Choice] = []
            # The stretches of the join from each branch's end up to the first branch.
            stretches: list[_PieceB] = []
            choice = _Choice([])
            above = first.track
            for pos, (k, line) in enumerate(zip(order, branch_ends, strict=True)):
                e = line[i]
                if e.open or e.point is None or e.point != point:
                    self._settle(e, None)
                    continue
                wire = joins[k] if k < len(joins) else None
                run = self._run(e.track, e.anchor, LaneOf(net), wire, point, number=True)
                self.leaving.add((e.anchor, e.track))
                if wire is None and k == leaves:
                    pending += [*e.pending, run]
                else:
                    self._settle(e, wire)
                if pos:
                    piece = _PieceB(above, e.track, None, point)
                    above = e.track
                    self.nets[net].pieces.append(piece)
                    self.steps.append(("piece", net))
                    # The line goes on from the first branch's place, so the stretch from
                    # the end that it leaves from up to there carries the leaving wire.
                    if pos <= last:
                        pending.append(piece)
                    stretches = [*stretches, piece]
                    wire = joins[k] if k < len(joins) else None
                    if leaves is None and wire is not None and not e.open:
                        choice.options.append((wire, stretches))
            if choice.options:
                pending.append(choice)
            out.append(
                _End(LaneOf(net), first.track, None, point, pending=pending, open=point is None)
            )
        return out + ends[n:]

    # ── Lines, runs and nets ──────────────────────────────────────────

    def _drop(self, feed: _End, track: int) -> _End:
        """Return an end on *track*, reached from *feed* by a net that drops from it.

        A feed that is not a lane, such as the end of a row, gets a net in
        the channel after it. A run reaches that net from the feed, unless a
        run already leaves the feed on its track and passes the net's lane.
        """
        if track == feed.track or feed.open or feed.point is None:
            return _End(
                feed.anchor,
                track,
                feed.pin,
                feed.point,
                open=feed.open or (track != feed.track and feed.point is None),
            )
        if feed.net is None:
            drops = feed.drops
            assert drops is not None, feed
            if drops.channel is None:
                drops.channel = self._channel("drops", drops.after)
            net = self._net(feed.point, drops.channel, feed.track, lane=feed.lane)
            if (feed.anchor, feed.track) in self.leaving:
                self.nets[net].through.append(feed.track)
            else:
                self._run(feed.track, feed.anchor, LaneOf(net), None, feed.point, number=False)
                self.leaving.add((feed.anchor, feed.track))
            feed.net = net
            feed.anchor = LaneOf(net)
        self._tap(feed.net, track)
        return _End(feed.anchor, track, feed.pin, feed.point)

    def _tap(self, net: int, track: int) -> None:
        """Extend *net* down to *track*, where a level line meets it."""
        found = self.nets[net]
        if found.last is not None and found.last != track:
            found.pieces.append(_PieceB(found.last, track, None, found.point))
            self.steps.append(("piece", net))
        found.last = track

    def _run_to(
        self, end: _End, anchor: Anchor, pin: BuiltPinAt | None, point: str | None = None
    ) -> None:
        """Make the run from *end* to *anchor* on the same track, ending at *pin*.

        The run, and the runs and pieces that *end* has pending, belong to
        the wire that the built project names on *pin*.
        """
        self._connect(end, anchor, pin.point if pin else None, pin.wire if pin else None)

    def _connect(self, end: _End, anchor: Anchor, point: str | None, wire: str | None) -> None:
        """Make the run from *end* to *anchor*, drawn only when the build joins the two.

        *point* is the point that the built project has *anchor* on. The
        run is drawn when *end* is on the same point. Otherwise the run is
        open: it takes its room, and no line is drawn. This function decides
        whether a line reaches the in pin of a part, a terminal or a core, and
        whether it reaches an arrow to another sheet.

        Other methods still compare points on their own: `_or` for the split
        and for each branch's stub to the join, `_item` for a name inside a
        header, `_return` for a Return pin and the right rail, and `_drop`.
        A later step is to make them all call one function.
        """
        drawn = not end.open and end.point is not None and end.point == point
        self._settle(end, wire if drawn else None)
        self._run(
            end.track,
            end.anchor,
            anchor,
            wire if drawn else None,
            point if drawn else None,
            number=True,
            open=not drawn,
        )
        if drawn:
            self.leaving.add((end.anchor, end.track))

    def _settle(self, end: _End, wire: str | None) -> None:
        """Give *end*'s pending runs and pieces the wire *wire*."""
        for made in end.pending:
            if isinstance(made, _Choice):
                for option, stretches in made.options:
                    if wire is not None and option == wire:
                        for piece in stretches:
                            piece.wire = wire
                continue
            made.wire = wire
        end.pending = []

    def _widen(self, ends: list[_End], n: int) -> list[_End]:
        """Return *ends* with an open end added on each next track, up to *n* ends."""
        ends = list(ends)
        while len(ends) < n:
            last = ends[-1]
            ends.append(_End(last.anchor, self._next(last.track), None, None, open=True))
        return ends

    def _run(
        self,
        track: int,
        start: Anchor,
        end: Anchor,
        wire: str | None,
        point: str | None,
        number: bool,
        open: bool = False,
    ) -> _RunB:
        run = _RunB(track, start, end, wire, point, number, open)
        self.steps.append(("run", len(self.runs)))
        self.runs.append(run)
        return run

    def _net(
        self, point: str | None, channel: int, top: int | None, lane: int | None = None
    ) -> int:
        """Make a net in *channel* and return its id.

        The net goes on lane *lane*, or on the lane after the channel's last
        net. It starts at track *top*, or at its first tap when *top* is None.
        """
        nets = self.channels[channel].nets
        found = _NetB(point, channel, len(nets) if lane is None else lane, top, last=top)
        self.nets.append(found)
        nets.append(len(self.nets) - 1)
        return len(self.nets) - 1

    def _channel(
        self, kind: Literal["rails", "drops", "split", "join", "returns"], after: tuple[Anchor, ...]
    ) -> int:
        self.channels.append(_ChannelB(kind, after))
        return len(self.channels) - 1

    # ── Bands, glyphs and labels ──────────────────────────────────────

    def _band(
        self,
        kind: Literal["block", "column", "row", "branch"],
        n: int,
        nested: bool = False,
        arrow: bool = False,
        on: int | None = None,
    ) -> list[int]:
        """Make a band of *n* tracks and return them.

        A band on the column band *on* starts on that band's tracks.
        """
        tracks: list[int] = []
        if on is not None:
            tracks = list(self.bands[on].tracks[:n])
        while len(tracks) < n:
            tracks.append(self.ntracks)
            self.ntracks += 1
        band = Band(len(self.bands), kind, tuple(tracks), on, nested, arrow)
        self.bands.append(band)
        self.band_tracks.append(tracks)
        self.steps.append(("band", band.id))
        for track in tracks:
            self.band_of[track] = tracks
        return tracks

    def _next(self, track: int) -> int:
        """Return the track below *track* in its band, adding one when the band has no more."""
        tracks = self.band_of[track]
        i = tracks.index(track) + 1
        if i == len(tracks):
            tracks.append(self.ntracks)
            self.band_of[self.ntracks] = tracks
            self.ntracks += 1
        return tracks[i]

    def _column(self, kind: Literal["lead", "group", "sources", "end", "return"]) -> int:
        self.columns.append(Column(len(self.columns), kind, ()))
        return len(self.columns) - 1

    def _glyph(
        self,
        kind: Literal["part", "terminal", "core", "arrow", "end"],
        ref: BuiltPartRef | None,
        symbol: str,
        tracks: list[int],
        column: int,
        point: str | None = None,
        ins: tuple[str | None, ...] = (),
        outs: tuple[str | None, ...] = (),
    ) -> int:
        glyph = Glyph(len(self.glyphs), kind, ref, symbol, tuple(tracks), column, point, ins, outs)
        self.glyphs.append(glyph)
        found = self.columns[column]
        self.columns[column] = Column(found.id, found.kind, (*found.glyphs, glyph.id))
        self.steps.append(("glyph", glyph.id))
        return glyph.id

    def _label(
        self,
        kind: Literal["rail", "name", "beside", "comment"],
        text: str,
        point: str | None,
        track: int | None = None,
        net: int | None = None,
        glyph: int | None = None,
        at: Anchor | None = None,
    ) -> int:
        label = Label(len(self.labels), kind, text, point, track, net, glyph, at)
        self.labels.append(label)
        self.steps.append(("label", label.id))
        return label.id

    # ── The result ────────────────────────────────────────────────────

    def _freeze(self) -> Rungs:
        runs = tuple(
            Run(i, r.track, r.start, r.end, r.wire, r.point, r.number, r.open)
            for i, r in enumerate(self.runs)
        )
        taps: dict[int, list[Tap]] = {}
        for run in runs:
            if run.open:
                continue
            if isinstance(run.start, LaneOf):
                taps.setdefault(run.start.net, []).append(Tap(run.track, "right"))
            if isinstance(run.end, LaneOf):
                taps.setdefault(run.end.net, []).append(Tap(run.track, "left"))
        nets = tuple(
            Net(
                i,
                n.point,
                n.channel,
                n.lane,
                n.top,
                n.head,
                n.supply,
                n.arrow,
                (*(Tap(t, "through") for t in n.through), *taps.get(i, ())),
                tuple(Piece(p.top, p.bottom, p.wire, p.point) for p in n.pieces),
            )
            for i, n in enumerate(self.nets)
        )
        channels = tuple(
            Channel(i, c.kind, c.after, tuple(c.nets), tuple(c.slots))
            for i, c in enumerate(self.channels)
        )
        return Rungs(
            self.sheet.number,
            self.sheet.title,
            self.ntracks,
            tuple(replace(b, tracks=tuple(self.band_tracks[b.id])) for b in self.bands),
            tuple(self.glyphs),
            tuple(self.columns),
            channels,
            nets,
            runs,
            tuple(self.labels),
            tuple(self.steps),
        )

    # ── Lookups ───────────────────────────────────────────────────────

    def _symbol(self, ref: BuiltPartRef) -> str:
        if ref.device in self.strips or ref.part is None:
            return "terminal"
        return self.symbols.get((ref.device, ref.part), "box")

    def _kind(self, ref: BuiltPartRef) -> Literal["part", "terminal", "core"]:
        if self._symbol(ref) != "terminal":
            return "part"
        return "core" if ref.device in self.cables else "terminal"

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


class _Pins(TypedDict):
    """The built points of a glyph's pins, as `Glyph.ins` and `Glyph.outs` hold them."""

    ins: tuple[str | None, ...]
    outs: tuple[str | None, ...]


def _pins(ref: BuiltPartRef, n: int) -> _Pins:
    """Return the built point where each of *n* lines enters *ref* and where it leaves."""
    lines = [ref.pins[i] if i < len(ref.pins) else () for i in range(n)]
    return {
        "ins": tuple(pins[0].point if pins else None for pins in lines),
        "outs": tuple(pins[-1].point if pins else None for pins in lines),
    }


def _named_start(item: BuiltItem | BuiltLines) -> bool:
    """Say whether *item* starts at a rail or a point, which the line before it does not reach."""
    match item:
        case BuiltRailRef() | BuiltPointRef():
            return True
        case BuiltBranches(kind="and"):
            return bool(item.items) and _named_start(item.items[0])
        case BuiltBranches():
            # An `Or` whose every branch starts at a rail or a point.
            return bool(item.items) and all(_named_start(i) for i in item.items)
    return False


def _width(item: BuiltItem | BuiltLines) -> int:
    """Return the number of lines that *item* runs on."""
    match item:
        case BuiltPartRef():
            return max(len(item.pins), 1)
        case BuiltLines():
            return max(len(item.places), 1)
        case BuiltPointRef():
            # A name of several points is as wide as its points wherever it appears.
            return max(len(item.points), 1)
        case BuiltBranches():
            return max((_width(i) for i in item.items), default=1)
    return 1


def _lines(item: BuiltRow | BuiltEnd) -> int:
    """Return the number of lines that a row brings to its end, or that an end takes."""
    if isinstance(item, BuiltEnd):
        return _width(item.item)
    n = max((_width(i) for i in item.items), default=1)
    if item.body and isinstance(item.body[0], BuiltEnd):
        n = max(n, _width(item.body[0].item))
    return n


def _span(item: BuiltRow | BuiltEnd) -> int:
    """Return the number of tracks that *item* needs: the most lines of any glyph on its lines.

    A row's first body item goes on the row's lines, so the row needs its
    tracks too. A load needs a track for each of its Return pins.
    """
    if isinstance(item, BuiltEnd):
        n = _width(item.item)
        if item.kind == "load" and isinstance(item.item, BuiltPartRef):
            returns = {pin.pin for line in item.item.pins[:n] for pin in line[1:]}
            n = max(n, len(returns))
        return n
    n = _lines(item)
    if item.body and not isinstance(item.body[0], BuiltPower):
        n = max(n, _span(item.body[0]))
    return n
