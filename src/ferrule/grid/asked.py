"""Say what a sheet asks its pages to draw, from the built project alone.

`asks(built, sheet, used)` returns an `Asked`: the pins, the parts, the
names, the returns and the terminals that the rows of the sheet need, and
where each row goes on from each of its pins. `users(sheet, screws)` returns
the blocks from a bank whose rows use each terminal of the bank.

`ferrule.grid.nets` compares the pages with both. Its docstring states each
rule that decides what a sheet asks for. `asks()` and `users()` read no grid,
and only `Users.block()` takes a port of a page, to look it up. This module
never reads `ferrule.grid.claims`, because a mistake there would then hide the
fault that it makes on a page.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass, field, replace
from itertools import zip_longest
from typing import TYPE_CHECKING, NamedTuple

from ferrule.built import (
    BuiltBankRef,
    BuiltBranches,
    BuiltEnd,
    BuiltGround,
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
    BuiltWindow,
    chained_cords,
    odd_returns,
)
from ferrule.grid.boxed import PinArrow
from ferrule.grid.joined import Meeting, rows_in
from ferrule.grid.outlets import Outlet, Outlets
from ferrule.grid.screws import Screws
from ferrule.ids import BankId, RailId, tag_of

if TYPE_CHECKING:
    from ferrule.grid.cells import Port
    from ferrule.ids import NodeId, WireId

_Step = tuple[set["NodeId"], "NodeId"]
"""A pin that a line of a row runs into, after the pins and the points that the line comes from."""


class Users(NamedTuple):
    """The blocks from a bank whose rows use each terminal of the bank, by the `id()` of the block (`Screws.homes`).

    `blocks` holds the block of each row that names a terminal or takes a
    wire from it. A row outside such a block counts as 0. `takers` holds the
    block of the row that takes each wire, by the terminal and the wire. A
    wire that a row outside such a block takes has no entry there. Rows of
    two blocks can take one wire, as two outputs of a PLC at V1 do, and the
    first row draws it. `left` holds each block whose rail a row leaves, with
    the bar of the bank. A row whose first item only goes on from a terminal
    that a row above draws leaves no rail. A row leaves no rail either when
    another row draws its wire from the bank.
    """

    blocks: dict[NodeId, set[int]]
    takers: dict[tuple[NodeId, WireId], int]
    left: set[tuple[int, NodeId]]

    def block(self, port: Port) -> int:
        """Return the block whose row takes a wire from the symbol at *port*, or 0."""
        if port.pin is None:
            return 0
        found = (self.takers.get((port.pin, wire), 0) for wire in port.wires)
        return next(filter(None, found), 0)


def users(sheet: BuiltSheet, screws: Screws) -> Users:
    """Return the blocks from a bank whose rows use each terminal of *sheet*."""
    homes = screws.homes(sheet.blocks)
    found = Users({}, {}, set())
    # The wires that the items above have drawn. A header draws its wire before any load, sense or
    # feed that brings the same one.
    drawn: set[WireId | None] = set()
    headed = {
        line[0].wire
        for row in rows_in(sheet.blocks)
        for head in row.items
        for ref in _parts(head)
        for line in ref.pins
        if line
    }

    def walk(item: BuiltPower | BuiltRow | BuiltEnd) -> None:
        heads: tuple[BuiltItem, ...] = ()
        if not isinstance(item, BuiltPower):
            heads = (item.item,) if isinstance(item, BuiltEnd) else item.items
        # The places that the line into the first item starts at or runs to.
        first: set[NodeId | None] = set()
        for k, into in (
            (k, line[0])
            for k, head in enumerate(heads)
            for ref in _parts(head)
            for line in ref.pins
            if line
        ):
            far = screws.far(into.wire, into.pin)
            fresh = into.wire not in (drawn | headed if isinstance(item, BuiltEnd) else drawn)
            if not k:
                first.add(screws.one(into.pin))
                first.add(screws.one(far) if far and fresh else None)
            drawn.add(into.wire)
            # No line leaves the terminal at the end of a row.
            for pin in (far, None if isinstance(item, BuiltEnd) else into.pin):
                if pin is not None:
                    home = homes.get((id(item), screws.one(pin)), 0)
                    found.blocks.setdefault(pin, set()).add(home)
                    if pin == far and into.wire is not None and home:
                        found.takers.setdefault((pin, into.wire), home)
                        if fresh and screws.one(pin) in first:
                            found.left.add((home, screws.one(pin)))
        for each in () if isinstance(item, BuiltEnd) else item.body:
            walk(each)

    for block in sheet.blocks:
        walk(block)
    return found


@dataclass
class Asked:
    """What a sheet asks its pages to draw.

    `named` holds the pins of the headers and the ends, and `started` the
    pins that the blocks start at. `outputs` holds the rails and supplies
    of the point of each other pin that a block starts at, such as an
    output of a supply, by the pin. `rails` holds the name of each rail
    that a block starts from or returns to. `parts`
    counts the part references of the headers and the ends, by device and
    part. `pins` holds the first and the last pin of each line of those
    parts. The contacts of an odd return count in all three.
    `returns` holds the Return pin of each line of each load, with its
    point. For a Return pin with an odd return, it holds the pin that the
    line leaves the last contact at, and `switched` counts the odd returns
    that end on that pin. `led` holds each output that the symbol of a load
    draws and a wire lands on, by its pin. `outlets` holds each output that
    this sheet and another one both draw, one of them at the symbol of the
    device. The flag says whether the symbol is on this sheet. `away` holds
    the points of each `as` name that a block of another sheet starts from.
    `full` holds what each symbol of a full bank stands for: a wire that an
    item brings to the bank, or the `id()` of an item that brings none.
    `screws` holds each terminal and each core where a place of the sheet
    puts an end of a wire (`BuiltWire.places`). It leaves out those of `by_name`, which holds each
    one that an `as` name in a header stands for. `into` holds each wire
    that the build brings into the first pin of a line that a header or
    an end names, by the pin. `before` holds the pins and the points that
    a row's line comes from, by the pin that the line runs into. `left`
    holds what a row goes on to from each pin. That is the next pin in the
    row, or the last pin of another branch of an `Or`, when a wire leads to
    it from the pin or from another terminal of its bar. It is also the point
    of an `as` name that the row ends at. Each comes with the pins that such
    a wire starts at. For a row that runs along a bar to the next terminal,
    that is the next terminal. `marks` counts the rows that end on each
    earth rail, by the name of the rail.
    """

    named: set[NodeId] = field(default_factory=set)
    rails: set[NodeId] = field(default_factory=set)
    started: set[NodeId] = field(default_factory=set)
    outputs: dict[NodeId, tuple[NodeId, ...]] = field(default_factory=dict)
    parts: dict[tuple[str, str | None], int] = field(default_factory=dict)
    pins: dict[tuple[str, str | None], set[NodeId]] = field(default_factory=dict)
    returns: dict[NodeId, NodeId] = field(default_factory=dict)
    switched: dict[NodeId, int] = field(default_factory=dict)
    led: dict[NodeId, Outlet] = field(default_factory=dict)
    outlets: set[tuple[NodeId, bool]] = field(default_factory=set)
    away: set[NodeId] = field(default_factory=set)
    full: dict[BankId, set[WireId | int]] = field(default_factory=dict)
    screws: set[NodeId] = field(default_factory=set)
    by_name: set[NodeId] = field(default_factory=set)
    into: dict[NodeId, set[WireId]] = field(default_factory=dict)
    before: dict[NodeId, set[NodeId]] = field(default_factory=dict)
    left: dict[NodeId, dict[NodeId, set[NodeId]]] = field(default_factory=dict)
    marks: Counter[str] = field(default_factory=Counter)

    def leave(self, pin: NodeId, to: NodeId, start: NodeId) -> None:
        """Note that a row goes on from *pin* to *to*, and that the line to *to* can leave *start*."""
        self.left.setdefault(pin, {}).setdefault(to, set()).add(start)


def asks(built: BuiltProject, sheet: BuiltSheet, used: Users) -> Asked:
    """Return what *sheet* asks its page to draw. *used* is what `users` returns for it."""
    screws = Screws(built)
    strips = screws.strips
    supplied = {p.id: p.rails for p in built.points if p.origin == "rail" and p.name}
    elsewhere = {
        name
        for other in built.sheets
        if other is not sheet
        for block in other.blocks
        for name in _starts(block)
    }
    uses = Counter(name for each in built.sheets for block in each.blocks for name in _uses(block))
    # The odd return of each Return pin that has one, by the pin.
    switched = odd_returns(built)
    lands = {pin: cords.lands for pin, cords in chained_cords(built).items()}
    found = Asked()
    on: dict[NodeId, frozenset[NodeId]] = {p.id: frozenset(p.pins) for p in built.points}
    steps: list[_Step] = []
    # The points of the `as` names in the headers, and the names that a line starts at because a
    # block or a `ret=` names them.
    headed: set[NodeId] = set()
    begun: set[BuiltPointRef] = set()
    outlets = Outlets(built)
    found.outlets |= {(pin, False) for pin in outlets.used if outlets.elsewhere(sheet.number, pin)}
    # The Return pins on a cable that a load above ends at. What stands after such a pin is drawn once.
    cabled: set[NodeId] = set()

    def returns(ref: BuiltRef) -> list[BuiltRef]:
        """Note where each Return pin of load *ref* ends, and return the contacts of its odd returns.

        The line of a Return pin with an odd return ends at the last pin
        of the last contact. Loads that share a Return pin on a cable join
        before its core, so only the first of them notes what follows.
        """
        contacts: list[BuiltRef] = []
        seen = set(cabled)
        for line in ref.pins:
            if len(line) < 2 or line[-1].pin in seen:
                continue
            last: BuiltPinAt | None = line[-1]
            seen.add(line[-1].pin)
            if line[-1].pin in lands:
                cabled.add(line[-1].pin)
            chain = switched.get(line[-1].pin)
            for contact in chain.contacts if chain else ():
                contacts.append(contact)
                into = contact.pins[0] if contact.pins else ()
                last = into[-1] if into else None
            if last is None or last.point is None:
                continue
            found.returns[last.pin] = last.point
            if chain is not None:
                found.switched[last.pin] = found.switched.get(last.pin, 0) + 1
        return contacts

    def nowhere(ref: BuiltRef) -> bool:
        """Say whether *ref* is a bank that no wire ends at."""
        return bool(ref.pins) and all(line and screws.bare(line[0].pin) for line in ref.pins)

    def idle(item: BuiltPower | BuiltRow | BuiltEnd) -> bool:
        """Say whether *item* only feeds banks that no wire ends at, so that the page draws none of it."""
        if isinstance(item, BuiltEnd):
            return not isinstance(item.item, BuiltGround) and all(map(nowhere, _parts(item.item)))
        return isinstance(item, BuiltPower) and bool(item.body) and all(map(idle, item.body))

    def walk(
        item: BuiltPower | BuiltRow | BuiltEnd,
        lines: list[set[NodeId]],
        ended: Mapping[NodeId, set[NodeId]],
    ) -> None:
        # *lines* holds the pins and the points that each line into *item* comes from, and *ended*
        # the pins that the rows around *item* end at, by the point of the row's `as` name.
        if isinstance(item, BuiltPower) and idle(item):
            return
        match item:
            case BuiltEnd():
                _follow(item.item, lines, steps)
            case BuiltRow():
                for each in item.items:
                    lines = _follow(each, lines, steps)
            case BuiltPower():
                lines = [line for source in item.sources for line in _follow(source, [], [])]
                # A block that starts at the name of a row around it goes on from the row's line.
                lines = [line.union(*(ended.get(each, ()) for each in line)) for line in lines]
        match item:
            case BuiltEnd():
                if isinstance(item.item, BuiltGround):
                    found.marks[item.item.name] += 1
                heads: tuple[BuiltItem, ...] = (item.item,)
                for ref in _parts(item.item) if item.kind == "load" else ():
                    heads += tuple(returns(ref))
                for outlet in outlets.of(sheet.number, item.item):
                    if outlet.name is not None:
                        found.led[outlet.at.pin] = outlet
                        found.outlets |= {(outlet.at.pin, True)} if outlet.away else set()
            case BuiltRow():
                heads = item.items
                headed.update(p for name in _uses(replace(item, body=())) for p in name.points)
                inside = Counter(name for each in item.body for name in _starts(each))
                for name in item.points:
                    if isinstance(name, PinArrow):
                        # `undrawn_ends()` asks for this arrow, by its wire.
                        continue
                    # A row with a body needs no line to the name when only blocks in it use the name.
                    needed = not item.body or uses[name] > inside[name]
                    for point in name.points:
                        # A point lists a bank and not its terminals.
                        last = {
                            each
                            for each in set().union(*lines)
                            if screws.bank_of.get(each, each) in on[point]
                        }
                        ended = {**ended, point: last}
                        for each in last if needed else ():
                            found.leave(each, point, each)
                    if name in elsewhere:
                        found.away.update(name.points)
            case BuiltPower():
                heads = ()
                names = (*item.sources, item.ret)
                begun.update(name for name in names if isinstance(name, BuiltPointRef))
                found.rails.update(
                    RailId(source.name)
                    for source in item.sources
                    if isinstance(source, BuiltRailRef)
                )
                # The pin that each line of the block starts at. The name of a supply output's
                # rail stands for a one-pin start on it. A bank is a rail too, and `screws` asks
                # for the terminal that each of its rows passes.
                for ref in (ref for source in item.sources for ref in _parts(source)):
                    if isinstance(ref, BuiltBankRef):
                        bank = BankId(ref.device, ref.part)
                        # The name of a full bank lists only the rail.
                        if (id(item), screws.one(bank)) in used.left and not screws.landed(bank):
                            found.rails.add(bank)
                        continue
                    for line in ref.pins:
                        rails = supplied.get(line[-1].point) if line and line[-1].point else None
                        if len(line) == 1 and rails is not None:
                            found.outputs[line[-1].pin] = rails
                        elif line:
                            found.started.add(line[-1].pin)
        for ref in (ref for head in heads for ref in _parts(head)):
            key = (ref.device, ref.part)
            if nowhere(ref):
                continue
            # The page draws a terminal or a core once, however many items name it, and `named` asks
            # for its cell. An item can have no pin, because the build reports its line.
            if ref.device not in strips or not any(ref.pins):
                found.parts[key] = found.parts.get(key, 0) + 1
            for line in ref.pins:
                if line and isinstance(line[0].pin, BankId):
                    found.full.setdefault(line[0].pin, set()).add(line[0].wire or id(ref))
            pins = found.pins.setdefault(key, set())
            pins.update(pin.pin for line in ref.pins if line for pin in (line[0], line[-1]))
            for line in filter(None, ref.pins):
                found.named.update(pin.pin for pin in (line[0], line[-1]))
                # A wire to a pin in a ZIPLink cable ends at the module's terminal.
                into = lands.get(line[0].pin, line[0].pin) if line[0].wire else line[0].pin
                wires = found.into.setdefault(into, set())
                wires.update([line[0].wire] if line[0].wire is not None else [])
        if not isinstance(item, BuiltEnd):
            for each in item.body:
                walk(each, lines, ended)

    # Each end of a wire at a terminal or a core that a place of the sheet puts there.
    for wire in built.wires:
        ends = wire.drawn or (wire.start, wire.end)
        found.screws.update(
            end
            for end, places in zip(ends, wire.places, strict=True)
            if tag_of(end) in strips and any(p.sheet == sheet.number for p in places)
        )
    for block in sheet.blocks:
        walk(block, [], {})
    for wire in built.wires:
        if wire.point in headed:
            found.by_name.update(wire.drawn or (wire.start, wire.end))
    found.by_name &= found.screws - found.named - found.started
    for other in built.sheets if found.by_name else ():
        found.by_name -= _row_ends(other.blocks, begun)
    found.screws -= found.by_name
    for come, pin in steps:
        found.before.setdefault(pin, set()).update(come)
    # The wires at each terminal and at the others of its bar, with the two ends of each.
    at: dict[NodeId, list[tuple[WireId, NodeId, NodeId]]] = {}
    for wire in built.wires:
        one, two = wire.drawn or (wire.start, wire.end)
        if wire.kind != "bar":
            at.setdefault(screws.one(one), []).append((wire.id, one, two))
            at.setdefault(screws.one(two), []).append((wire.id, two, one))
    for come, pin in steps:
        # A row goes on from a terminal to the next pin, or to another branch that ends with it.
        ends = {lands.get(pin, pin), *come}
        for each in come:
            for wire, near, far in at.get(screws.one(each), ()):
                # The bar joins two of its own terminals, so a row between them needs no line.
                barred = near != each and screws.one(far) == screws.one(each)
                comes = wire in found.into.get(each, ()) or far in found.before.get(each, ())
                if far in ends and not comes and not barred:
                    found.leave(each, far, near)
    # A row that goes on from a terminal can come to it along the bar. The line from the terminal
    # before it stands for no wire, and another item that names one of the two can draw it. No cell
    # draws a bank that no wire ends at.
    times = Counter(pin for _, pin in steps)
    for come, pin in reversed(steps):
        once = times[pin] == 1 and not screws.bare(pin)
        for each in come if pin in found.left and once else ():
            if times[each] == 1 and each != pin and screws.one(each) == screws.one(pin):
                found.leave(each, pin, pin)
    return found


def _starts(item: BuiltPower | BuiltRow | BuiltEnd) -> list[BuiltPointRef]:
    """Return the `as` name of each point that a block in *item* starts from, at any depth."""
    if isinstance(item, BuiltEnd):
        return []
    found = [name for each in item.body for name in _starts(each)]
    if isinstance(item, BuiltPower):
        found += [s for s in item.sources if isinstance(s, BuiltPointRef) and s.name]
    return found


def _uses(item: BuiltPower | BuiltRow | BuiltEnd) -> list[BuiltPointRef]:
    """Return the `as` name that each block, `ret=` and header in *item* names, at any depth."""
    if isinstance(item, BuiltEnd):
        return []
    heads = (*item.sources, item.ret) if isinstance(item, BuiltPower) else item.items
    todo: list[BuiltItem | None] = list(heads)
    found = [name for each in item.body for name in _uses(each)]
    while todo:
        each = todo.pop()
        if isinstance(each, BuiltBranches):
            todo += each.items
        elif isinstance(each, BuiltPointRef) and each.name:
            found.append(each)
    return found


def _row_ends(
    items: Sequence[BuiltPower | BuiltRow | BuiltEnd], names: Set[BuiltPointRef]
) -> set[NodeId]:
    """Return where the lines of each row with one of *names* end, in *items* at any depth."""
    found: set[NodeId] = set()
    for item in items:
        if isinstance(item, BuiltEnd):
            continue
        if isinstance(item, BuiltRow) and not names.isdisjoint(item.points):
            lines: list[set[NodeId]] = []
            for each in item.items:
                lines = _follow(each, lines, [])
            found.update(*lines)
        found |= _row_ends(item.body, names)
    return found


def _follow(item: BuiltItem, lines: list[set[NodeId]], steps: list[_Step]) -> list[set[NodeId]]:
    """Return the pins and the points that each line leaves *item* from.

    *lines* holds those that each line into *item* comes from. The function
    adds a step to *steps* for each pin that a line runs into.
    """
    match item:
        case BuiltPartRef() | BuiltBankRef():
            into = zip_longest(item.pins, lines[: len(item.pins)], fillvalue=())
            steps += [(set(come), line[0].pin) for line, come in into if line]
            return [{line[-1].pin} if line else set() for line in item.pins]
        case BuiltPointRef():
            return [{point} for point in item.points]
        case BuiltWindow():
            return lines
        case BuiltBranches() if item.kind != "or":
            for each in item.items:
                lines = _follow(each, lines, steps)
            return lines
        case Meeting():
            joins: list[set[NodeId]] = [set() for _ in item.points]
            for each, into, onto in zip(item.items, item.into, item.onto, strict=True):
                come = [lines[i] if i < len(lines) else set() for i in into]
                for i, line in zip(onto, _follow(each, come, steps), strict=True):
                    joins[i] |= line
            return joins
        case BuiltBranches():
            outs = [_follow(each, lines, steps) for each in item.items]
            return [set().union(*line) for line in zip_longest(*outs, fillvalue=())]
        case BuiltLines():
            each_line = zip_longest(item.places, lines[: len(item.places)], fillvalue=None)
            return [
                line
                for place, come in each_line
                if place is not None
                for line in _follow(place, [come or set()], steps)
            ]
        case _:
            return [set()]


def _parts(item: BuiltItem) -> list[BuiltRef]:
    """Return each part reference in *item*, at any depth."""
    match item:
        case BuiltPartRef() | BuiltBankRef():
            return [item]
        case BuiltLines():
            return list(item.places)
        case BuiltBranches():
            return [ref for each in item.items for ref in _parts(each)]
        case _:
            return []
