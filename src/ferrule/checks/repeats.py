"""The checks on a row that the drawing has twice, and on rows that end at one load or input."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Hashable, Iterator, Sequence
from itertools import chain

from ferrule.checks._common import joined, sources_at
from ferrule.checks.headers import code_in
from ferrule.collected import Connection
from ferrule.findings import Finding, finding
from ferrule.grammar import And, Or, elements
from ferrule.hints import Code, Hint, code_list
from ferrule.model import Model
from ferrule.movers import moved_in_panel, trips
from ferrule.names import without_side
from ferrule.parts import Terminal, Through
from ferrule.project import (
    Element,
    Endpoint,
    Ground,
    Lines,
    PowerBlock,
    Windows,
    WireBlock,
    name_order,
)

_Row = tuple[Endpoint, tuple[PowerBlock | WireBlock, ...]]
"""The end of a row, and the blocks around it from the outside in."""


def row_twice(model: Model) -> list[Finding]:
    """Warn about each row that an earlier row of the drawing repeats.

    A repeated row makes no second wire, and the sheets draw its wires again.
    Two rows are the same when they start at the same points, with the same
    `ret=`, pass the same places and end on the same place. Their wire
    numbers, their wire details and their comments are the same too. A part
    that both rows pass through or feed is a `contact-twice` error, so this
    check leaves those rows out.
    """
    rows: dict[Hashable, list[Endpoint]] = {}
    for row, blocks in _rows(model):
        if not _told(model, row):
            path = (*chain(*map(_block, blocks)), row.verb, row.comment, _key(row.element))
            rows.setdefault(path, []).append(row)
    found = []
    for same in rows.values():
        first, *others = sorted(same, key=_spot)
        for row in others:
            # A loop can write both rows with one line.
            at = dict.fromkeys((row.where, first.where))
            found.append(
                finding(
                    "row-twice",
                    *at,
                    problem="The drawing has this row twice. The wire list has its wires once, and "
                    "the sheets draw them twice.",
                    hint="remove one of the two rows, or correct this one if you meant another place",
                    level="warning",
                )
            )
    return found


_MEET = {"contact-twice", "rows-joined", "supplies-meet", "paths-meet", "outputs-both-on"}
_MEET |= {"bypassed", "short-when-closed"}
"""The findings that already say that some rows meet."""


def ends_meet(model: Model, found: Sequence[Finding]) -> list[Finding]:
    """Warn about each load or input of one line that wires from several headers land on.

    The sheets draw it once for each row, so it looks like several devices.
    All such ends on one point get one finding, in the second header, because
    one `Or` can replace their headers. Rows to a terminal don't count. An end
    that a row feeds with no contact gets no finding. Neither do rows that
    start at different sources, or rows that *found*, the findings of the
    other checks, reports together.

    The sheets draw a motor once for the rows of several lines that end at
    it. Those rows get a warning about their wires (`_own_wires`).
    """
    pins: dict[int, set[int]] = {}
    wires: dict[int, set[int]] = {}
    for c in model.collected.connections:
        if c.kind == "row":
            pins.setdefault(id(c.element), set()).add(c.b)
            wires.setdefault(c.b, set()).add(c.a)
    points: dict[int, list[_Row]] = {}
    for row in sorted(_rows(model), key=lambda row: _spot(row[0])):
        on = pins.get(id(row[0].element), set())
        if row[0].verb != "feed" and len(on) == 1 and len(wires[pin := min(on)]) > 1:
            if pin in model.point_of and not sources_at(model, pin):
                points.setdefault(model.point_of[pin], []).append(row)
    meet = []
    for rows in points.values():
        ways = [*{id(blocks[-1]): blocks for _, blocks in rows}.values()]
        places = {el.where for *_, block in ways for el in elements(block)}
        told = any({at.where for at in f.frames} <= places for f in found if f.code in _MEET)
        powers = [[b for b in blocks if isinstance(b, PowerBlock)][-1] for blocks in ways]
        begun = {n for power in powers for n in model.collected.begun(power) if n is not None}
        sources = {at for n in begun if (at := sources_at(model, n))}
        if told or len(ways) < 2 or len(sources) > 1:
            continue
        names = {_key(el): el.text for end, _ in rows for el in elements(end)}
        problem = (
            f"More than one row ends at {joined([*names.values()])}. The sheets draw the end of "
            "each row, so one device looks like several."
        )
        ends = [row for *_, block in ways for row in block.body if isinstance(row, Endpoint)]
        if more := {el.text for end in ends for el in elements(end) if _key(el) not in names}:
            text = joined(sorted(more, key=name_order))
            problem += f" One wire joins these rows, so each of their contacts switches {text} too."
        hint = _one_header(ways) or (
            "write one header with an Or that has a branch for each of these rows, such as "
            "Or(PB1, And(A, PB2)), and put each of their rows in it once. Begin a branch with a name "
            "from `as` when its row starts at another point, or when other rows use that point too"
        )
        second = next(end for end, blocks in rows if blocks[-1] is not ways[0][-1])
        at = dict.fromkeys([second.where, *(end.where for end, _ in rows)])
        meet.append(finding("ends-meet", *at, problem=problem, hint=hint, level="warning"))
    return meet + _own_wires(model)


def _own_wires(model: Model) -> list[Finding]:
    """Warn about rows that each run a wire from one location to the same screw in another one.

    Two contactors in a panel can feed one motor in the field, or one
    disconnect there. Each row that ends on the motor then has a wire of its
    own that leaves the panel. A wire counts when it comes from a contact
    that something in the panel moves, or from an overload. At a motor, it
    counts from any pole. Rows of one line that end at a load or an input have
    the warning above. A wire from a screw that the row names is where the
    drawing wants it. So is a wire from or to a terminal or a core. Rows that
    end at the same pins get one finding, which names the first pin.
    """
    nodes = model.collected.nodes
    rows = {id(el): row for row, _ in _rows(model) for el in elements(row)}
    passed = {end: el for el, _, end in model.collected.passes}
    lines = Counter(id(c.element) for c in model.collected.connections if c.kind == "row")
    # The wires to each screw from one location, by the node that each starts at.
    fed: dict[tuple[int, str], dict[int, Connection]] = {}
    for c, _ in model.wire_of:
        row, start, el = rows.get(id(c.element)), passed.get(c.a), c.element
        if c.kind != "row" or c.screw or not (row and start and el):
            continue
        if row.verb != "feed" and lines[id(el)] == 1:
            continue
        here, there = nodes[c.a], nodes[c.b]
        if not (here.device and there.device and here.location and there.location):
            continue
        way = start.device, start.part or ""
        if el.part in el.device.motors or moved_in_panel(*way) or trips(*way):
            if here.location != there.location:
                fed.setdefault((c.b, here.location), {})[c.a] = c
    found: dict[frozenset[int], Finding] = {}
    for (end, _), wires in sorted(fed.items()):
        met = sorted({id(c.element) for c in wires.values()}, key=lambda n: _spot(rows[n]))
        if len(met) < 2 or frozenset(met) in found:
            continue
        starts = sorted(wires)
        load = nodes[end]
        assert load.device
        names = joined([*dict.fromkeys(passed[n].text for n in starts)])
        found[frozenset(met)] = finding(
            "ends-meet",
            *dict.fromkeys(rows[n].where for n in (*met[1:], met[0])),
            problem=f"{names} each have a wire of their own to {load.text}.",
            hint="end these rows with feed() on one overload or on the same banks of terminals, and "
            f"start one row to {load.device.tag} there",
            level="warning",
        )
    return list(found.values())


def _one_header(ways: Sequence[tuple[PowerBlock | WireBlock, ...]]) -> Hint | None:
    """Return the hint with the header that replaces the innermost ones of *ways*, or None.

    They must stand in one block, with no name after `as`. A sensor can't end
    a branch of an `Or`. A loop writes several headers with the same words. A
    name that the file binds twice can stand for two devices in these headers,
    and in one line it can't.
    """
    branches = []
    for *_, block in ways:
        if isinstance(block, PowerBlock) or block.points or isinstance(block.header[-1], Windows):
            return None
        codes = [code_in(item) for item in block.header]
        branches.append(codes[0] if len(codes) == 1 else Code("And(", code_list(codes), ")"))
    if len({bs[:-1] for bs in ways}) > 1 or len({bs[-1].where for bs in ways}) < len(ways):
        return None
    named: dict[tuple[str, str], set[Hashable]] = {}
    ends = {
        id(row.element) for *_, block in ways for row in block.body if isinstance(row, Endpoint)
    }
    for el in (el for *_, block in ways for el in elements(block)):
        words = str(el.words)
        text = without_side(words)
        # In `SW[0].contact[1]`, the device is `SW[0]`.
        device = re.split(r"(?<=\])|[.(]", text)[0]
        # A bare `K1` is the contact in a header, and the coil at an end.
        place = "end" if id(el) in ends else "header"
        named.setdefault((place, text), set()).add((id(el.device), el.part))
        named.setdefault(("device", device), set()).add(id(el.device))
    if any(len(things) > 1 for things in named.values()):
        return None
    code = Code("wire(Or(", code_list(branches), "))")
    return Hint("write ", code, " in place of these headers, and put each of their rows in it once")


def _rows(model: Model) -> Iterator[_Row]:
    """Yield each row of the drawing."""
    todo: list[tuple[PowerBlock | WireBlock, ...]]
    todo = [(block,) for sheet in model.project.sheets for block in sheet.body]
    for blocks in todo:
        for item in blocks[-1].body:
            if isinstance(item, Endpoint):
                yield item, blocks
            else:
                todo.append((*blocks, item))


def _block(block: PowerBlock | WireBlock) -> tuple[Hashable, ...]:
    """Return what *block* adds to the path of its rows.

    Each place of a `wire()` header is an entry of its own, so a header in a
    header is the same path as one header with the places of both. A header
    with a contact or another part gets a value of its own, so no row in it
    is a repeat. `contact-twice` reports the part.
    """
    if isinstance(block, PowerBlock):
        return ((block.comment, *map(_key, block.sources), _key(block.ret)),)
    if any(_parts(item) for item in block.header):
        return (id(block),)
    said = (block.comment, *(point.name for point in block.points))
    return *map(_key, block.header), *(text for text in said if text is not None)


def _key(item: object) -> Hashable:
    """Return what tells *item*, a place in a row, from the other places."""
    match item:
        case Element():
            said = (item.labels, *item.details.words)
            return id(item.device), item.part, item.screw, item.nc, said
        case Lines():
            return tuple(map(_key, item.places))
        case Windows():
            return item.bare, *map(_key, item.entries)
        case Or():
            return "Or", *map(_key, item.branches)
        case And():
            return "And", *map(_key, item.items)
        case Ground():
            return id(item.rail)
    return id(item)


def _parts(item: object) -> bool:
    """Say whether *item* of a `wire()` header has a part that is no terminal, core or sensor."""
    match item:
        case Element():
            return not isinstance(item.device.parts.get(item.part or ""), Terminal)
        case Or():
            return any(map(_parts, item.branches))
        case And():
            return any(map(_parts, item.items))
    return False


def _told(model: Model, row: Endpoint) -> bool:
    """Say whether another check reports the end of *row*, or a second `feed()` on it."""
    end = row.element
    if not isinstance(end, Element):
        return False
    if end.part is None:
        return end.screw is None
    fed = row.verb == "feed" and isinstance(end.device.parts[end.part], Through)
    return fed and id(end) not in model.shared


def _spot(row: Endpoint) -> tuple[str, int, int, int]:
    return row.where.file, row.where.line, row.where.col, row.seq
