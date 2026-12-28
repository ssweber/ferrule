"""Join the rows of a sheet that end at one place, so that the page draws the place once.

Two contactors can feed one motor, each in a row of its own:

    with power(L1, L2, L3), wire(CB1):
        with wire(M1): feed((TB1[11], TB1[12], TB1[13]))
        with wire(M2): feed((TB1[13], TB1[12], TB1[11]))
    with power(TB1[11], TB1[12], TB1[13]): load(MTR1)

`rows_joined()` returns the build with one row in their place. Its header
starts with a `Meeting`, an `Or` whose branches are the headers of the
rows. The terminals follow it. The composer then draws one joint, one set
of terminals and one motor. The composer and the check of
`ferrule.grid.nets` both read the build through `rows_joined()`. It compares
pins and names, and it asks nothing about the types of the devices.

Two rows join when all of this holds:

- They follow each other on one sheet, and each has two lines or more.
- Each is a header with one load or feed under it. Blocks and
  headers can stand in each other, as long as each holds one item.
- They start from the same lines. Both stand in one `power()` or `wire()`,
  or the second stands in a `power()` of its own that names the same rails,
  pins or `as` names as the first. It can name them in any order.
- They end at the same pins, in any order, with the same verb.
- The build has the ends of their headers on the same points.

The rows can also name the same terminals or cores just before their end.
The page then draws those once, after the joint. A block can come right
after joined rows and name the pins that they end at, in the order of the
first row. Its rows then go on from those pins. A third row is one more
branch.

The lines keep the order that each row gives them, on both sides of a
branch (`Meeting.into`, `Meeting.onto`). So a row that swaps two lines at
its start crosses them at its start, and a row that swaps them at its end
crosses them at its end.

The page prints each `comment()` by the row that it describes. The comments
of joined rows stand by the branch of the row (`Meeting.rows`), and so does
the comment of its load or feed. The comment of a block that goes on from
the terminals stands by the first row, because the first row draws them.

The other rows stay as the drawing file has them, and the page draws the
place once for each row:

- rows on two sheets, or with another row or block between them
- rows from two sources, such as a feeder and a generator
- rows of one line, as in a control circuit
- rows that end at different pins of a motor, as in a star-delta starter
- a row whose header ends in `as` names
- a load with a `Return` pin, and a block with its own `ret=`
- a way to the motor that a `.pin()` states
- a first row that turns the lines at its start, because it stands in a
  `power()` of its own

Joined rows are one row to the cut, so no page ends between them. The sheet
can then need one page more than with its rows apart, and the rows still
join. When a cut would go through joined rows, or a row fits on no page,
`ferrule.grid.page` composes the whole sheet with its rows apart
(`Grid.apart`). Each later row then ends at the first terminals or cores
after which an earlier row names the same places, as a `feed` does. So the
page draws each wire to the motor once, in any order of these rows. A row
that shares only the motor with the earlier rows draws the motor again. So
does a row that doesn't join, because a row of another motor stands between.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise, takewhile
from typing import NamedTuple, TypeAlias

from ferrule.boxes import Box, box, header
from ferrule.built import (
    BuiltBankRef,
    BuiltBranches,
    BuiltEnd,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRef,
    BuiltRow,
    BuiltSheet,
    BuiltWire,
    cutting,
    part_refs,
)
from ferrule.grid.cells import Grid
from ferrule.ids import CoreId, NodeId, TerminalId, WireId

_Body: TypeAlias = "BuiltPower | BuiltRow | BuiltEnd"
_Places: TypeAlias = tuple[BuiltItem, ...]
_Order: TypeAlias = tuple[int, ...]
_Wires: TypeAlias = Mapping[WireId, BuiltWire]


@dataclass(frozen=True)
class Meeting(BuiltBranches):
    """An `Or` that stands for the headers of several rows, whose lines can cross.

    `into[k][i]` is the line of the row that line i of branch k comes from,
    and `onto[k][i]` the line that it joins. `joins[line][k]` is the wire
    that branch k brings to the place where the rows meet. `rows[k]` holds
    each block, row and end of the drawing file whose comment stands by
    branch k, the outermost first.
    """

    into: tuple[_Order, ...] = ()
    onto: tuple[_Order, ...] = ()
    rows: tuple[tuple[_Body, ...], ...] = ()


def branch_line(found: Box, k: int, line: int) -> int:
    """Return the line of branch *k* of the `Or` *found* that line *line* of the `Or` enters."""
    return found.item.into[k].index(line) if isinstance(found.item, Meeting) else line


def rows_joined(built: BuiltProject, number: int, apart: bool = False) -> BuiltProject:
    """Return *built* with the rows of sheet *number* that end at one place as one row.

    The value is *built* itself when no rows join. With *apart*, each of
    these rows stays a row of its own, and the page draws the end that
    several of them share once (`_cut_short`).

    The build can chain the screws of two contactors, so that one set of
    wires goes out to the motor. `BuiltWire.drawn` then holds the ends of
    each wire as two rows draw it. A joined row draws the screws of the
    chain, so there the wire has its own ends. The pin after the joint
    names the wire that ends at it, whichever row that wire comes from.
    """
    (sheet,) = (each for each in built.sheets if each.number == number)
    wires = {wire.id: wire for wire in built.wires}
    blocks = _folded(None, sheet.blocks, wires)
    rows = [row for row in rows_in(blocks) if any(_joints(_line(row)))]
    if not rows:
        return built
    if apart:
        blocks = sheet.blocks
        for row in rows:
            held = (row.body, *(each for met, _ in _joints(_line(row)) for each in met.rows))
            blocks = _cut_short(blocks, {id(item) for each in held for item in each}, [])
        rows = []
    for row in rows:
        refs = [ref for item in _line(row) for ref in part_refs(item)]
        pins = {pin.pin for ref in refs for line in ref.pins for pin in line}
        for meeting, after in _joints(_line(row)):
            for line, others in zip(_lines(after), meeting.joins, strict=True):
                for name in (line[0].wire, *others):
                    wire = wires[name] if name is not None else None
                    if wire is not None and wire.drawn and {wire.start, wire.end} <= pins:
                        wires[wire.id] = replace(wire, drawn=None)
    return replace(
        built,
        wires=list(wires.values()),
        sheets=tuple(replace(s, blocks=blocks) if s is sheet else s for s in built.sheets),
    )


def as_drawn(built: BuiltProject, pages: Iterable[Grid]) -> BuiltProject:
    """Return *built* with the rows that end at one place as each sheet of *pages* draws them."""
    for number, apart in {(int(page.label.partition(".")[0]), page.apart) for page in pages}:
        built = rows_joined(built, number, apart)
    return built


def meeting_wires(built: BuiltProject, sheet: BuiltSheet) -> dict[WireId, tuple[WireId, ...]]:
    """Return the other wires that end at the pin after each joint of *sheet*, by the wire that the pin names.

    A wire that runs from one contactor to the next ends at no such pin.
    """
    wires = {wire.id: wire for wire in built.wires}
    found: dict[WireId, tuple[WireId, ...]] = {}
    for row in rows_in(sheet.blocks):
        for meeting, after in _joints(_line(row)):
            for line, others in zip(_lines(after), meeting.joins, strict=True):
                pin, first = line[0].pin, line[0].wire
                if first is not None:
                    there = {
                        w
                        for w in others
                        if w is not None and pin in (wires[w].drawn or _own(wires[w]))
                    }
                    found[first] = tuple(sorted(there - {first}))
    return found


def _own(wire: BuiltWire) -> tuple[NodeId, NodeId]:
    """Return the ends of *wire* itself, also when the rows draw it to another screw of its chain."""
    return (wire.start, wire.end)


def rows_in(body: Sequence[_Body]) -> Iterator[BuiltRow]:
    """Yield each row in *body*, at any depth."""
    for item in body:
        if isinstance(item, BuiltRow):
            yield item
        if not isinstance(item, BuiltEnd):
            yield from rows_in(item.body)


def _line(row: BuiltRow) -> tuple[BuiltItem, ...]:
    """Return the items of *row*, and what stands at its ends."""
    return (*row.items, *(each.item for each in row.body if isinstance(each, BuiltEnd)))


def _joints(items: Sequence[BuiltItem]) -> Iterator[tuple[Meeting, BuiltItem]]:
    """Yield each `Meeting` in *items*, at any depth, with the item after it."""
    for item, after in pairwise(items):
        if isinstance(item, Meeting):
            yield item, after
    for item in items:
        if isinstance(item, BuiltBranches):
            for branch in (item.items,) if item.kind == "and" else ((i,) for i in item.items):
                yield from _joints(branch)


def _folded(
    around: BuiltPower | BuiltRow | None, body: Sequence[_Body], wires: _Wires
) -> tuple[_Body, ...]:
    """Return *body*, which stands in *around*, with one row for the rows that meet."""
    found: list[_Body] = []
    for item in body:
        if not isinstance(item, BuiltEnd):
            item = replace(item, body=_folded(item, item.body, wires))
        one = _met(around, found[-1], item, wires) if found else None
        if one is None:
            found.append(item)
        else:
            found[-1] = one
    return tuple(found)


def _cut_short(body: Sequence[_Body], group: set[int], drawn: list[_Places]) -> tuple[_Body, ...]:
    """Return *body* with each row of *group* cut where an earlier row names the same places up to its end.

    *group* holds the `id()` of each load and feed of the rows, and *drawn*
    the places of each earlier row. The row ends at the first terminals or
    cores that both name, as a `feed` does. A row inside it stays, with no
    header, for its comment.
    """
    found: list[_Body] = []
    for item in body:
        way = _way(item)
        if way is None or id(way.end) not in group:
            inside = () if isinstance(item, BuiltEnd) else _cut_short(item.body, group, drawn)
            found.append(replace(item, body=inside) if inside else item)
            continue
        places = (*way.items, way.end.item)
        same = max((_shared(places, each) for each in drawn), default=0)
        # A block can go on from the terminals where the rows end.
        sources = item.sources if isinstance(item, BuiltPower) else ()
        starts = BuiltLines(tuple(each for each in sources if isinstance(each, BuiltPartRef)))
        drawn.append((starts, *places))
        if same:
            kept = {id(each) for each in way.items[:-same]}
            item = replace(way.end, kind="feed", item=way.items[-same])
            for each in reversed(way.rows[:-1]):
                if isinstance(each, BuiltRow):
                    each = replace(each, items=tuple(i for i in each.items if id(i) in kept))
                item = replace(each, body=(item,))
        found.append(item)
    return tuple(found)


def _shared(one: _Places, two: _Places) -> int:
    """Return how many terminals and cores *one* and *two* both name just before their last place."""
    onto = _turned(one[-1], two[-1])
    pairs = zip(reversed(one[:-1]), reversed(two[:-1]), strict=False)
    same = takewhile(lambda pair: _passes(pair[0]) and onto == _turned(*pair), pairs)
    return len([*same]) if onto else 0


def _met(
    around: BuiltPower | BuiltRow | None, last: _Body, item: _Body, wires: _Wires
) -> _Body | None:
    """Return *last*, an item in *around*, with the rows of *item* in it, or None when they stay apart.

    *item* follows *last*. A block can also join the last row inside *last*,
    or go on from the end of that row.
    """
    if around is not None and (one := _both(around, last, item, wires)) is not None:
        return one
    if not isinstance(item, BuiltPower) or isinstance(last, BuiltEnd) or not last.body:
        return None
    if isinstance(last, BuiltRow) and (one := _going_on(last, item)) is not None:
        return one
    if isinstance(last, BuiltPower) and last.ret is not None:
        return None
    one = _met(last, last.body[-1], item, wires)
    return None if one is None else replace(last, body=(*last.body[:-1], one))


class _Way(NamedTuple):
    """A row that can join another one: its header, its end, and each block, row and end in it.

    `starts` says what each line starts from when the row has a `power()` of its own.
    """

    starts: tuple[object, ...] | None
    items: tuple[BuiltItem, ...]
    end: BuiltEnd
    rows: tuple[_Body, ...]


def _way(item: _Body) -> _Way | None:
    """Return *item* as a row that can join another one, or None."""
    starts: tuple[object, ...] | None = None
    items: tuple[BuiltItem, ...] = ()
    rows: list[_Body] = []
    while not isinstance(item, BuiltEnd):
        if len(item.body) != 1:
            return None
        if isinstance(item, BuiltRow):
            if item.points:
                return None
            items += item.items
        elif item.ret is not None or items or starts is not None:
            return None
        else:
            starts = _starts(item.sources)
        rows.append(item)
        item = item.body[0]
    lines = _lines(item.item)
    if item.kind == "sense" or (item.kind == "load" and any(len(line) > 1 for line in lines)):
        return None
    return _Way(starts, items, item, (*rows, item))


def _both(
    around: BuiltPower | BuiltRow, first: _Body, second: _Body, wires: _Wires
) -> BuiltRow | None:
    """Return the row that stands for *first* and *second*, two items in *around*, or None when they stay apart."""
    one, two = _way(first), _way(second)
    if one is None or two is None or one.end.kind != two.end.kind:
        return None
    lines = _starts(around.sources if isinstance(around, BuiltPower) else around.points)
    onto = _turned(two.end.item, one.end.item)
    n = len(onto)
    into = [_order(way.starts, lines, n) for way in (one, two)]
    straight = tuple(range(n))
    if n < 2 or not into[1] or into[0] != straight:
        return None
    # The terminals and the cores that both rows name before their end.
    k = _shared((*two.items, two.end.item), (*one.items, one.end.item))
    heads = [way.items[: len(way.items) - k] for way in (one, two)]
    tails = [way.items[len(way.items) - k :] for way in (one, two)]
    if not all(_wide(head, n) for head in heads):
        return None
    points, others = (_outs(head) for head in heads)
    if None in points or [points[i] for i in onto] != list(others):
        return None
    # The place after the joint, as each row names it, and the wire that each row brings there.
    after, again = ((*tail, way.end.item)[0] for tail, way in zip(tails, (one, two), strict=True))
    pins = [line[0] for line in _lines(after)]
    brings = [_lines(again)[onto.index(i)][0].wire for i in range(n)]
    for i, (pin, other) in enumerate(zip(pins, brings, strict=True)):
        # The pin names the wire that ends at it. The other wire can end at a contactor.
        if (
            pin.wire
            and other
            and pin.pin not in _own(wires[pin.wire])
            and pin.pin in _own(wires[other])
        ):
            pins[i], brings[i] = replace(pin, wire=other), pin.wire
    after = _with_pins(after, pins)
    *shared, end = (after, *tails[0][1:], one.end.item) if tails[0] else (after,)
    head = heads[0][0]
    if len(heads[0]) == 1 and isinstance(head, Meeting):
        # The rows above meet at this place too.
        met = replace(head, rows=((*head.rows[0], *one.rows), *head.rows[1:]))
    else:
        met = Meeting(
            "or",
            (_branch(heads[0]),),
            ((None,),) * n,
            (0,) * n,
            points,
            (straight,),
            (straight,),
            (one.rows,),
        )
    met = replace(
        met,
        items=(*met.items, _branch(heads[1])),
        joins=tuple((*line, wire) for line, wire in zip(met.joins, brings, strict=True)),
        into=(*met.into, into[1]),
        onto=(*met.onto, onto),
        rows=(*met.rows, two.rows),
    )
    return BuiltRow(
        (met, *shared),
        (replace(one.end, item=end, comment=None),),
        (),
        (),
        None,
        first.file,
        first.line,
    )


def _with_pins(item: BuiltItem, pins: Sequence[BuiltPinAt]) -> BuiltItem:
    """Return *item* with *pins* in the place of the first pin of each of its lines."""
    left = iter(pins)

    def one(ref: BuiltRef) -> BuiltRef:
        return replace(ref, pins=tuple((next(left), *line[1:]) for line in ref.pins))

    if isinstance(item, BuiltLines):
        return replace(item, places=tuple(one(ref) for ref in item.places))
    return one(item) if isinstance(item, BuiltPartRef | BuiltBankRef) else item


def _going_on(row: BuiltRow, block: BuiltPower) -> BuiltRow | None:
    """Return *row* with the body of *block*, when *row* joins rows and *block* starts where they end."""
    end = row.body[0]
    if len(row.body) > 1 or not isinstance(end, BuiltEnd) or end.kind != "feed":
        return None
    at = next((i for i, item in enumerate(row.items) if isinstance(item, Meeting)), None)
    if block.ret is not None or at is None:
        return None
    if [line[-1].pin for line in _lines(end.item)] != list(_starts(block.sources)):
        return None
    met = row.items[at]
    assert isinstance(met, Meeting)
    met = replace(met, rows=((*met.rows[0], end, block), *met.rows[1:]))
    items = (*row.items[:at], met, *row.items[at + 1 :], end.item)
    return replace(row, items=items, body=block.body)


def _branch(items: tuple[BuiltItem, ...]) -> BuiltItem:
    """Return the header *items* as one branch of an `Or`."""
    return items[0] if len(items) == 1 else BuiltBranches("and", items)


def _starts(sources: Sequence[BuiltItem]) -> tuple[object, ...]:
    """Return what each line of *sources* starts from: a rail, a line of an `as` name, or a pin."""
    found: list[object] = []
    for source in sources:
        match source:
            case BuiltPointRef():
                found += [(source, i) for i in range(max(len(source.points), 1))]
            case BuiltPartRef() if all(source.pins):
                found += [line[-1].pin for line in source.pins]
            case BuiltLines():
                found += _starts(source.places)
            case _:
                # The build picks the terminals of a bank for each block, so a bank equals nothing.
                found.append(source if isinstance(source, BuiltRailRef) else object())
    return tuple(found)


def _order(starts: tuple[object, ...] | None, lines: tuple[object, ...], n: int) -> _Order:
    """Return which of *lines* each of the *n* lines of a row starts from, or () when they are other lines.

    *starts* is None for a row that stands in the block of *lines*.
    """
    if starts is None:
        return tuple(range(n))
    found = tuple(lines.index(each) for each in starts if each in lines)
    return found if len(starts) == n and sorted(found) == list(range(n)) else ()


def _lines(item: BuiltItem) -> list[tuple[BuiltPinAt, ...]]:
    """Return the pins of each line of *item*, a part or a group of parts, or [] for another item."""
    refs = item.places if isinstance(item, BuiltLines) else (item,)
    found = [
        line for ref in refs if isinstance(ref, BuiltPartRef | BuiltBankRef) for line in ref.pins
    ]
    return found if all(found) else []


def _turned(second: BuiltItem, first: BuiltItem) -> _Order:
    """Return the line of *first* with the pins of each line of *second*, or () when their pins differ."""
    one, two = ([tuple(pin.pin for pin in line) for line in _lines(i)] for i in (first, second))
    if len(set(one)) != len(one) or sorted(map(str, one)) != sorted(map(str, two)):
        return ()
    return tuple(one.index(pins) for pins in two)


def _passes(item: BuiltItem) -> bool:
    """Say whether *item* is terminals or cores, which several rows can name."""
    pins: list[NodeId] = [pin.pin for line in _lines(item) for pin in line]
    return bool(pins) and all(isinstance(pin, TerminalId | CoreId) for pin in pins)


def _wide(items: tuple[BuiltItem, ...], n: int) -> bool:
    """Say whether *n* lines run into the header *items* and out of it."""
    parts = cutting(items)
    return bool(parts) and box(parts[0], {}).lines == n == len(_outs(items))


def _outs(items: Sequence[BuiltItem]) -> tuple[NodeId | None, ...]:
    """Return the point of each line that leaves the header *items*."""
    found = header(items, {})
    while found.kind == "series" and found.boxes:
        found = found.boxes[-1]
    return found.outs
