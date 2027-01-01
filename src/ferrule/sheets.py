"""Turn the recorded sheets, strips, `.pin()` entries and cables into a renderer's plain data.

The build calls these once the model is resolved. They copy what the drawing
file says, in source order. From the resolved model they add the ids of the
points that `as` names, the pins and points that each part in a row uses,
the pins that each `.pin()` connects and the point of each terminal of a strip.
A renderer reads the result from the built project and never needs the recorder.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from itertools import count
from typing import TYPE_CHECKING, Literal, assert_never

from ferrule.bars import bars as bars_for
from ferrule.built import (
    BuiltBankRef,
    BuiltBar,
    BuiltBranches,
    BuiltCable,
    BuiltEnd,
    BuiltGround,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPick,
    BuiltPin,
    BuiltPinAt,
    BuiltPlace,
    BuiltPointRef,
    BuiltPower,
    BuiltRailRef,
    BuiltRef,
    BuiltRow,
    BuiltSheet,
    BuiltStrip,
    BuiltStripTerminal,
    BuiltTerminalPart,
    BuiltWindow,
    RowWay,
    cutting,
    place_order,
)
from ferrule.cords import Mounted, land
from ferrule.declare import Location, Rail
from ferrule.grammar import And, Or
from ferrule.ids import BankId, CoreId, NodeId, PinId, RailId, SupplyId, TerminalId, WireId
from ferrule.parts import Terminal
from ferrule.project import (
    Element,
    Endpoint,
    Ground,
    Lines,
    Point,
    PowerBlock,
    Switched,
    Windows,
    WireBlock,
    part_name,
)
from ferrule.strips import Seat, TerminalPart

if TYPE_CHECKING:
    from collections.abc import Sequence

    from ferrule.collected import Connection, Kind, Place
    from ferrule.declare import Cable
    from ferrule.model import Model, ModelWire
    from ferrule.project import DeviceRec, SheetBlock
    from ferrule.strips import Strip


def sheet_numbers(
    sheets: list[SheetBlock],
) -> list[tuple[int, Literal["stated", "derived"]]]:
    """Return the number that the file gives each of *sheets*, and whether `number=` states it.

    A stated number is an anchor. Each sheet without `number=` takes one more
    than the sheet before it, in source order, so the sheets after
    `number=10` are 11, 12 and so on. If the first sheet has no
    `number=`, it is sheet 2, because sheet 1 is the cover. A derived number that
    another sheet has too is a `sheet-number` finding (`sheet_clash`), and
    `_own_numbers` then settles which sheet keeps it.
    """
    numbered: list[tuple[int, Literal["stated", "derived"]]] = []
    previous = 1
    for sheet in sheets:
        if sheet.number is not None:
            previous = sheet.number
            numbered.append((previous, "stated"))
        else:
            previous += 1
            numbered.append((previous, "derived"))
    return numbered


def _own_numbers(
    numbered: list[tuple[int, Literal["stated", "derived"]]],
) -> list[tuple[int, Literal["stated", "derived"]]]:
    """Return *numbered* with a number of its own for each sheet, so that the pages can always draw.

    When several sheets share a number, the first sheet that states it keeps
    it. If none states it, the first of them keeps it. Each of the others gets
    the next number after the highest.
    """
    keeps: dict[int, int] = {}
    for i in sorted(range(len(numbered)), key=lambda i: numbered[i][1] == "derived"):
        keeps.setdefault(numbered[i][0], i)
    free = count(max(keeps, default=1) + 1)
    return [
        (number, origin) if keeps[number] == i else (next(free), "derived")
        for i, (number, origin) in enumerate(numbered)
    ]


_Item = Rail | Point | Element | Lines | Or | And


class Drawing:
    """Reads the rows, strips, `.pin()` entries and cables of a resolved model into plain data."""

    def __init__(self, model: Model) -> None:
        self.model = model
        project = model.project
        col = model.collected
        self.numbered = _own_numbers(sheet_numbers(project.sheets))
        self.numbers = {
            id(sheet): number
            for sheet, (number, _) in zip(project.sheets, self.numbered, strict=True)
        }
        # The nodes of each line that `as` names, by the Point's id.
        self.bound: dict[int, list[int]] = defaultdict(list)
        for point, node in col.bound:
            self.bound[id(point)].append(node)
        # The pins that a `.pin()` puts on each Point.
        # A renderer draws the pins of a block with the block, so they are left out.
        self.pinned: dict[int, set[PinId]] = defaultdict(set)
        for decl in project.pin_decls:
            if isinstance(decl.target, Point) and decl.device.drawn_as != "block":
                for name in col.effective[id(decl)]:
                    self.pinned[id(decl.target)].add(model.pin_id(col.pin(decl.device, name)))
        # The wires that end on each whole bank, by the id of the element that names it,
        # with the bank's node and the wire's index, in the order of `model.wires`. A wire whose
        # ends the rows draw at other screws is read as they draw it too.
        self.on_bank: dict[int, list[tuple[ModelWire, int, int]]] = defaultdict(list)
        for index, wire in enumerate(model.wires):
            ends = dict.fromkeys(
                (id(by), node)
                for c in (wire.connection, wire.drawn)
                if c is not None
                for node, by in ((c.a, c.a_by), (c.b, c.b_by))
                if by is not None
            )
            for key, node in ends:
                self.on_bank[key].append((wire, node, index))
        self.wire_ids = wire_ids(model)
        self.mounted = Mounted(model)
        self.askers = askers(model)
        # `lands` maps an element's id and a pin's node to the wire that a row or a `ret=`
        # draws to that pin. `joins` maps an `Or`'s id and the node at a branch's end to
        # the wire that joins that end. `named` maps a labeled supply output's node and
        # the id of its name to the wire between them. Each value is an index in `model.wires`.
        # `passed` maps the id of an element that names a window to the wires that pass through.
        # `grounds` maps the id of a `feed(PE)` to the node that its wire comes from, and to
        # the index of the wire.
        self.lands: dict[tuple[int, int], int] = {}
        self.grounds: dict[int, tuple[int, int]] = {}
        self.joins: dict[tuple[int, int], int] = {}
        self.named: dict[tuple[int, NodeId], int] = {}
        self.passed: dict[int, set[int]] = defaultdict(set)
        # `begins` has the same keys as `lands`, for the rows of a `chain()`. It maps each to the
        # place where the line of the chain starts.
        self.begins: dict[tuple[int, int], NodeId] = {}
        for c, start, index in model.chain_starts:
            at = model.id(start.a) if index is None else self.end_at(index, start.a)
            self.begins[id(c.element), c.b] = self.mounted.leads.get(at, at)
        for c, index in model.wire_of:
            for el in c.windows:
                self.passed[id(el)].add(index)
            if c.kind in ("row", "ret") and c.element is not None:
                self.lands.setdefault((id(c.element), c.b), index)
            elif c.ground is not None:
                self.grounds[id(c.ground)] = c.a, index
            elif c.kind == "or" and c.joins is not None:
                self.joins.setdefault((id(c.joins), c.a), index)
            elif c.kind == "supply":
                self.named.setdefault((c.a, col.nodes[c.b].id), index)
        # The ids of the `Or`s around the item that `item()` reads, outermost first.
        self.ors: list[int] = []

    def number(self, sheet: SheetBlock | None) -> int | None:
        """Return the number of *sheet*, or None for no sheet."""
        return None if sheet is None else self.numbers[id(sheet)]

    def places(self, found: frozenset[Place]) -> tuple[BuiltPlace, ...]:
        """Return the places of an end of a wire as plain data, sorted (`BuiltWire.places`)."""
        built = {
            BuiltPlace(p.kind, self.number(p.sheet), p.where.file, p.where.line) for p in found
        }
        return tuple(sorted(built, key=place_order))

    def sheets(self) -> list[BuiltSheet]:
        """Return every sheet, in source order, with its power blocks."""
        sheets = self.model.project.sheets
        return [
            BuiltSheet(
                number=number,
                origin=origin,
                title=sheet.title,
                show=tuple(item.tag for item in sheet.show),
                blocks=tuple(self.power(block) for block in sheet.body),
                file=sheet.where.file,
                line=sheet.where.line,
                marks=tuple(sheet.marks.items()),
                pictures=tuple(sheet.pictures),
            )
            for sheet, (number, origin) in zip(sheets, self.numbered, strict=True)
        ]

    def power(self, block: PowerBlock) -> BuiltPower:
        """Return *block* as plain data."""
        return BuiltPower(
            sources=tuple(self.item(source) for source in block.sources),
            ret=None if block.ret is None else self.target(block.ret),
            body=self.body(block.body),
            comment=block.comment,
            file=block.where.file,
            line=block.where.line,
        )

    def body(
        self, items: list[PowerBlock | WireBlock | Endpoint]
    ) -> tuple[BuiltPower | BuiltRow | BuiltEnd, ...]:
        """Return the blocks and ends of a body, in source order."""
        out: list[BuiltPower | BuiltRow | BuiltEnd] = []
        for item in items:
            match item:
                case PowerBlock():
                    out.append(self.power(item))
                case WireBlock():
                    out.append(self.row(item))
                case Endpoint():
                    out.append(
                        BuiltEnd(
                            kind=item.verb,
                            item=self.end(item.element),
                            comment=item.comment,
                            file=item.where.file,
                            line=item.where.line,
                        )
                    )
                case other:
                    assert_never(other)
        return tuple(out)

    def end(self, item: Element | Lines | Ground) -> BuiltRef | BuiltLines | BuiltGround:
        """Return the part, the places or the earth rail that a row ends on."""
        match item:
            case Element():
                return self.part(item)
            case Lines():
                return self.lines(item)
            case Ground():
                if (landed := self.grounds.get(id(item))) is None:
                    return BuiltGround(item.rail.name)
                line, index = landed
                pin = BuiltPinAt(RailId(item.rail.name), self.point_id(line), self.wire_ids[index])
                return BuiltGround(item.rail.name, ((pin,),))
            case other:
                assert_never(other)

    def row(self, block: WireBlock) -> BuiltRow:
        """Return the wire *block* as plain data."""
        return BuiltRow(
            items=self.series(block.header),
            body=self.body(block.body),
            points=tuple(self.point(p) for p in block.points),
            pinned=tuple(sorted({pin for p in block.points for pin in self.pinned[id(p)]})),
            comment=block.comment,
            file=block.where.file,
            line=block.where.line,
        )

    def series(self, items: Sequence[_Item | Windows]) -> tuple[BuiltItem, ...]:
        """Return *items*, which stand in series, as plain data, with an item for each window that a wire passes."""
        out: list[BuiltItem] = []
        for item in items:
            if not isinstance(item, Windows):
                made = self.item(item)
                # An And of sensors alone has no wire of its own, so its windows stand here.
                alone = isinstance(made, BuiltBranches) and made.items and not cutting(made.items)
                out += made.items if alone else [made]
                continue
            for k, el in enumerate(item.entries):
                if el is not None and id(el) in self.passed:
                    wires = tuple(self.wire_ids[index] for index in sorted(self.passed[id(el)]))
                    ref = self.part(el)
                    out.append(BuiltWindow(ref.device, ref.part, wires, None if item.bare else k))
        return tuple(out)

    def item(self, item: _Item) -> BuiltItem:
        """Return an item of a wire header or of a `power()` call as plain data."""
        match item:
            case Lines():
                return self.lines(item)
            case Or():
                self.ors.append(id(item))
                branches = tuple(self.item(branch) for branch in item.branches)
                joins, leaves = self.or_wires(item)
                points = tuple(self.join_point(i) for i in range(len(joins)))
                self.ors.pop()
                return BuiltBranches("or", branches, joins, leaves, points)
            case And():
                return BuiltBranches("and", self.series(item.items))
            case Rail() | Point() | Element():
                return self.target(item)
            case other:
                assert_never(other)

    def target(self, item: Rail | Point | Element) -> BuiltRailRef | BuiltPointRef | BuiltRef:
        """Return a rail, a point or a part that a row or a `.pin()` names."""
        match item:
            case Rail():
                return BuiltRailRef(item.name)
            case Point():
                return self.point(item)
            case Element():
                return self.part(item)
            case other:
                assert_never(other)

    def pin_target(
        self, target: Rail | Point | Element | Switched | None
    ) -> BuiltRailRef | BuiltPointRef | BuiltRef | BuiltBranches | None:
        """Return the point that a `.pin()` names, or the contacts and the point of an odd return."""
        match target:
            case None:
                return None
            case Switched():
                items = tuple(self.item(each) for each in target.items)
                return BuiltBranches("and", (*items, self.target(target.end)))
            case _:
                return self.target(target)

    def point(self, point: Point) -> BuiltPointRef:
        """Return *point* with the ids of the points that its lines reach."""
        ids = [self.point_id(node) for node in self.bound.get(id(point), ())]
        points = tuple(dict.fromkeys(i for i in ids if i is not None))
        return BuiltPointRef(point.name, points, point.wire.seq)

    def point_id(self, node: int) -> NodeId | None:
        """Return the id of the point that *node* is on, or None when it is on none."""
        model = self.model
        return model.points[model.point_of[node]].id if node in model.point_of else None

    def lines(self, lines: Lines) -> BuiltLines:
        """Return the places that a row names in parentheses."""
        return BuiltLines(tuple(self.part(el) for el in lines.places))

    def part(self, el: Element) -> BuiltRef:
        """Return the part that *el* names, with the pins and points of each of its lines."""
        paths = self.model.collected.paths.get(id(el), [])
        rec, part = el.device, el.part
        named = rec.parts.get(part) if part is not None else None
        if isinstance(named, Terminal) and named.bank:
            return self.bank(el, paths)
        # A terminal of a bank is drawn as a part of the bank.
        bar: str | None = None
        terminal: str | None = None
        if isinstance(named, Terminal) and named.in_bank is not None:
            bar, terminal = named.in_bank, str(TerminalId(rec.tag, named.pins[0].text))
        if rec.named_on is not None and rec.shown_on is rec.named_on and part in rec.named_as:
            # The part of a block is drawn as the part of its host,
            # unless its labels clash and it stays under its own tag.
            rec, part = rec.named_on, rec.named_as[part]
        elif part is not None:
            part = rec.built_name(part)
        text = el.text
        # A lead of a cordset is drawn at the sensor, so `CB["BK"]` is read as `PX1["BK"]`. A
        # screw of a field box is no lead, so it stays at the box.
        leads: dict[NodeId, PinId] = {}
        if id(rec) in self.mounted.flying and el.screw in rec.cores:
            core, first = land(self.model, rec, el.screw), self.mounted.users[id(rec)]
            rec, leads = self.mounted.sensors.get(core, first), self.mounted.leads
            text = text.replace(el.device.tag, rec.tag, 1)
        return BuiltPartRef(
            device=rec.tag,
            part=bar or part,
            text=text,
            written=el.written,
            nc=el.nc,
            labels=el.labels,
            screw=el.screw,
            terminal=terminal,
            pins=tuple(
                tuple(
                    BuiltPinAt(
                        leads.get(at := self.model.id(node), at),
                        self.point_id(node),
                        self.wire_to(el, node, el.labels[i] if i < len(el.labels) else None),
                        self.begins.get((id(el), node)),
                    )
                    for node in path
                )
                for i, path in enumerate(paths)
            ),
            mark=el.device.side_mark(el.part, el.nc),
        )

    def bank(self, el: Element, paths: list[tuple[int, ...]]) -> BuiltBankRef:
        """Return the bank that *el* names whole, with the wire and the terminal of each pick.

        The line draws the bank at the terminal of its first pick. With no
        pick, it draws the bank at the terminal that the row's wire lands
        on, because a row can share a wire that another row brings to that
        terminal. Otherwise it draws the bank itself.
        """
        model = self.model
        nodes = {node for path in paths for node in path}
        picks: list[BuiltPick] = []
        for wire, node, index in self.on_bank.get(id(el), ()):
            if node in nodes:
                # The end is the terminal that the build picked, or the bank when it is full.
                end = model.end_id(wire, node)
                assert isinstance(end, TerminalId | BankId), end
                picks.append(BuiltPick(end, self.wire_ids[index]))
        pins: list[tuple[BuiltPinAt, ...]] = []
        for path in paths:
            line: list[BuiltPinAt] = []
            for node in path:
                index = self.lands.get((id(el), node))
                lands = None if index is None else self.end_at(index, node)
                drawn = next((p.terminal for p in picks), lands or model.id(node))
                # Only the terminal that the row's wire lands on has the wire.
                landed = index is not None and lands == drawn
                wire = self.wire_ids[index] if landed and index is not None else None
                begin = self.begins.get((id(el), node))
                line.append(BuiltPinAt(drawn, self.point_id(node), wire, begin))
            pins.append(tuple(line))
        return BuiltBankRef(
            device=el.device.tag,
            part=el.part or "",
            # `TB1["6.."]` says where to count from, and the page draws the bank alone.
            text=part_name(el.device.tag, el.part or ""),
            written=el.written,
            labels=el.labels,
            pins=tuple(pins),
            picks=tuple(picks),
        )

    def end_at(self, index: int, node: int) -> NodeId:
        """Return the id of the end of wire *index* on *node*. On a bank, that is the wire's terminal."""
        wire, bars = self.model.wires[index], self.model.collected.bars
        ends = (wire.connection.a, wire.connection.b)
        return self.model.end_id(wire, next((n for n in ends if bars.get(n) == node), node))

    def wire_to(self, el: Element, node: int, label: str | None) -> WireId | None:
        """Return the id of the wire that the row draws to the pin *node* that *el* names.

        *label* is the name that the row writes on the pin's line, or None.
        """
        index = self.lands.get((id(el), node))
        if index is not None:
            # A row can name one terminal of a jumper bar and share a wire that lands on another.
            # The bar then feeds the terminal of the row, and the row brings no wire to it.
            wire, model = self.model.wires[index], self.model
            c = wire.drawn or wire.connection
            ends = (model.end_id(wire, c.a), model.end_id(wire, c.b))
            landed = node not in model.collected.bars or model.id(node) in ends
            return self.wire_ids[index] if landed else None
        if label is not None:
            index = self.named.get((node, SupplyId(label)))
            if index is not None:
                return self.wire_ids[index]
        return None

    def or_wires(
        self, item: Or
    ) -> tuple[tuple[tuple[WireId | None, ...], ...], tuple[int | None, ...]]:
        """Return `BuiltBranches.joins` and `BuiltBranches.leaves` for *item*.

        `item()` has pushed *item* onto `ors`. The wire that joins a
        branch's end can belong to an `Or` around *item*, when *item*'s ends
        on a line are separate terminals, or when *item* ends a branch of
        the `Or` around it.
        """
        col = self.model.collected
        ends = [col.branch_ends.get((id(item), k), []) for k in range(len(item.branches))]
        leaving = col.leaving.get(id(item), set())
        joins: list[tuple[WireId | None, ...]] = []
        leaves: list[int | None] = []
        for i in range(max((len(at) for at in ends), default=0)):
            seen: set[int] = set()
            wires: list[WireId | None] = []
            leave: int | None = None
            for k, branch in enumerate(ends):
                at = branch[i] if i < len(branch) else []
                node = at[0] if len(at) == 1 else None
                wire = None
                # A branch that ends on a node that an earlier branch ends on draws no wire.
                if node is not None and node not in seen:
                    seen.add(node)
                    wire = self.join_wire(node)
                    if wire is None and node in leaving and leave is None:
                        leave = k
                wires.append(wire)
            joins.append(tuple(wires))
            leaves.append(leave)
        return tuple(joins), tuple(leaves)

    def join_point(self, line: int) -> NodeId | None:
        """Return the id of the point that *line* of the innermost `Or` in `ors` joins on, or None.

        The collector states the node (`Collected.meets`). It is None when
        the build joins no end on the line.
        """
        meets = self.model.collected.meets.get(self.ors[-1], [])
        node = meets[line] if line < len(meets) else None
        return self.point_id(node) if node is not None else None

    def join_wire(self, node: int) -> WireId | None:
        """Return the id of the wire that joins *node*, at the end of a branch, to an `Or` around it."""
        for key in reversed(self.ors):
            index = self.joins.get((key, node))
            if index is not None:
                return self.wire_ids[index]
        return None

    def pins(self, rec: DeviceRec) -> tuple[BuiltPin, ...]:
        """Return the `.pin()` entries of *rec*, in the order of their declarations.

        That is the order of `project.pin_decls`. The entries of one
        `.pin({...})` call are in the order that the call writes them.
        """
        effective = self.model.collected.effective
        return tuple(
            BuiltPin(
                what=decl.what,
                pins=effective[id(decl)],
                target=self.pin_target(decl.target),
                jumpered=decl.jumpered,
                file=decl.where.file,
                line=decl.where.line,
            )
            for decl in self.model.project.pin_decls
            if decl.device is rec
        )

    def strips(self) -> list[BuiltStrip]:
        """Return each strip, in the order of their declarations, with its terminals."""
        return [self.strip(strip) for strip in self.model.project.strips]

    def strip(self, strip: Strip) -> BuiltStrip:
        """Return *strip* with each of its terminals, left to right."""
        rec = strip._rec
        col = self.model.collected
        banks = {bank.name: bank for bank in strip._banks}
        terminals: list[BuiltStripTerminal] = []
        bars: list[BuiltBar] = []
        for name, part in rec.parts.items():
            if isinstance(part, Terminal) and part.in_bank is not None:
                # The bank lists each of its terminals.
                continue
            point = self.point_id(col.pin(rec, name))
            if not (isinstance(part, Terminal) and part.bank):
                marking = part.pins[0].label or name
                rated, seat = strip._terminal_parts.get(name), strip._seats[name]
                terminals.append(_built_terminal(marking, name, None, point, rated, seat))
            elif name in banks:
                bank = banks[name]
                seats = (
                    replace(bank.first, position=bank.first.position + i)
                    for i in range(len(bank.marks))
                )
                terminals += [
                    _built_terminal(str(mark), name, name, point, bank.part, seat)
                    for mark, seat in zip(bank.marks, seats, strict=True)
                ]
                if bank.part is not None:
                    bars += [
                        BuiltBar(name, bar.part, bar.poles, bar.joins)
                        for bar in bars_for(len(bank.marks), bank.part.jumpers)
                    ]
        return BuiltStrip(
            tag=rec.tag,
            location=strip.location.name,
            terminals=tuple(terminals),
            combs=tuple(strip._combs),
            file=strip.where.file,
            line=strip.where.line,
            part=rec.part,
            maker=rec.maker,
            catalog=rec.catalog,
            bars=tuple(bars),
            stops=strip._stops,
        )


def _built_terminal(
    marking: str,
    part: str,
    bank: str | None,
    point: NodeId | None,
    rated: TerminalPart | None,
    seat: Seat,
) -> BuiltStripTerminal:
    """Return one terminal as plain data, with its part, its place and its color."""
    return BuiltStripTerminal(
        marking,
        part,
        bank,
        point,
        terminal_part=_built_part(rated),
        position=seat.position,
        level=seat.level,
        color=seat.color,
        order=None if rated is None else rated.order(seat.color),
    )


def _built_part(rated: TerminalPart | None) -> BuiltTerminalPart | None:
    """Return what the part class of terminals states as plain data, or None for no part."""
    if rated is None:
        return None
    return BuiltTerminalPart(
        part=rated.part,
        maker=rated.maker,
        catalog=rated.catalog,
        generic=rated.generic,
        part_class=rated.part_class,
        wires=rated.wires,
        levels=rated.levels,
        kind=rated.kind,
        amps=rated.amps,
        jumpers=rated.jumpers,
        colors=rated.colors,
    )


def askers(model: Model) -> list[Connection]:
    """Return the connection that asks for each wire of *model*, the first in the file.

    The list is in the order of `model.wires`. Several rows, `ret=` points
    and declarations can ask for one wire. When a row or a `ret=` asks for
    it, the list holds the one of those with the smallest file and line.
    Otherwise it holds the declaration with the smallest file and line.
    The order of the rows does not change the result. When no connection in
    `model.wire_of` asks for a wire, the list holds the wire's own
    connection.
    """

    def key(c: Connection) -> tuple[bool, str, int]:
        # A connection with a sheet comes from a row or a `ret=`.
        return (c.sheet is None, c.where.file, c.where.line)

    first: dict[int, Connection] = {}
    for c, index in model.wire_of:
        held = first.get(index)
        if held is None or key(c) < key(held):
            first[index] = c
    return [first.get(index, wire.connection) for index, wire in enumerate(model.wires)]


_WAYS: dict[Kind, tuple[RowWay, RowWay]] = {
    "row": ("leaves", "lands"),
    "ret": ("leaves", "lands"),
    "or": ("leaves", "leaves"),
}
"""How a row draws the connection of each kind at its `a` and its `b`. No row draws the other kinds."""


def row_ways(model: Model) -> list[tuple[RowWay | None, RowWay | None]]:
    """Return how the rows draw each wire of *model* at the cores that it ends on (`BuiltWire.ways`).

    The list is in the order of `model.wires`.
    """
    found: list[dict[int, set[RowWay]]] = [defaultdict(set) for _ in model.wires]
    for c, index in model.wire_of:
        # The contacts in a `.pin()` are connections of a row's kind, on no sheet.
        if c.sheet is not None and c.kind in _WAYS:
            for node, way in zip((c.a, c.b), _WAYS[c.kind], strict=True):
                # No line leaves the start of a later row of a `chain()` for that row.
                if isinstance(model.id(node), CoreId) and not (c.first and node == c.a):
                    found[index][node].add(way)

    def one(ways: set[RowWay]) -> RowWay | None:
        return next(iter(ways)) if len(ways) == 1 else None

    return [
        (one(ways[wire.connection.a]), one(ways[wire.connection.b]))
        for wire, ways in zip(model.wires, found, strict=True)
    ]


def wire_ids(model: Model) -> list[WireId]:
    """Return the id of each wire of *model*, in the order of `model.wires`.

    `BuiltWire.id` says how the id is made. A wire's own connection is the
    first one that asks for it, so it depends on the order of the rows. The
    id reads it only where every connection that asks for the wire agrees.
    """
    # The directions in which the connections that ask for each wire draw it, and the
    # places in the file that ask for it.
    col = model.collected
    directions: dict[int, set[bool]] = defaultdict(set)
    places: dict[int, list[tuple[str, int]]] = defaultdict(list)
    for c, index in model.wire_of:
        wire = model.wires[index]
        drawn = wire.drawn or wire.connection
        forward = col.same_place(c.a, drawn.a) and col.same_place(c.b, drawn.b)
        backward = col.same_place(c.a, drawn.b) and col.same_place(c.b, drawn.a)
        if forward != backward:
            directions[index].add(forward)
        places[index].append((c.where.file, c.where.line))
    ids = []
    for index, wire in enumerate(model.wires):
        drawn = wire.drawn or wire.connection
        a, b = model.end_id(wire, drawn.a), model.end_id(wire, drawn.b)
        if False in directions[index]:
            # Two connections ask for the wire in opposite directions.
            a, b = sorted((a, b))
        ids.append(WireId(a, b))
    # Group the wires whose ids print alike. The loop after this numbers the
    # second and later wires of each group, so that no two ids print the same text.
    same: dict[str, list[int]] = defaultdict(list)
    for index, made in enumerate(ids):
        same[str(made)].append(index)

    def order(index: int) -> tuple[bool, list[tuple[str, int]], int]:
        # The index decides only between two wires that agree on all the rest.
        wire = model.wires[index]
        where = wire.connection.where
        asked = sorted(places[index]) or [(where.file, where.line)]
        return (wire.connection.kind == "jumper", asked, index)

    for indexes in same.values():
        for n, index in enumerate(sorted(indexes, key=order)[1:], start=2):
            ids[index] = replace(ids[index], nth=n)
    return ids


def built_cables(cables: list[Cable]) -> list[BuiltCable]:
    """Return each of *cables*, in the order of their declarations."""
    out = []
    for cable in cables:
        ends = cable.ends
        link = ends is not None and not isinstance(ends[0], Location)
        places = (None, None) if ends is None else (_place(ends[0]), _place(ends[1]))
        out.append(
            BuiltCable(
                tag=cable.tag,
                description=cable.description,
                link=link,
                ends=None if ends is None else (_end(ends[0]), _end(ends[1])),
                places=places,
                cores=tuple(pin.text for pin in cable._rec.pins.values()),
                shield=None if cable.shield is None else cable.shield.name,
                file=cable.where.file,
                line=cable.where.line,
                part=type(cable).part,
                maker=type(cable).maker,
                catalog=type(cable).catalog,
                gauge=None if cable._rec.gauge is None else str(cable._rec.gauge),
                colors={cable._rec.pins[key].text: c for key, c in cable._colors.items()},
            )
        )
    return out


def _place(end: Location | Element) -> str | None:
    """Return the name of the location of one end of a cable, or None for a port whose device has none."""
    return end.name if isinstance(end, Location) else end.device.location_name


def _end(end: Location | Element) -> str:
    """Return how `BuiltCable.ends` writes one end: a location's name, or a port as `TAG.part`."""
    if isinstance(end, Location):
        return end.name
    return f"{end.device.tag}.{end.part}"
