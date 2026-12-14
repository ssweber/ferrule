"""Turn the recorded sheets, strips, `.pin()` entries and cables into a renderer's plain data.

The build calls these once the model is resolved. They copy what the drawing
file says, in source order. From the resolved model they add the ids of the
points that `as` names, the pins and points that each part in a row uses,
the pins that each `.pin()` connects, the point of each terminal of a strip,
and the sheet of each device drawn as a block. A renderer reads the result
from the built project and never needs the recorder (design §10).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import replace
from typing import TYPE_CHECKING, Literal, assert_never

from ferrule.built import (
    BuiltBankRef,
    BuiltBranches,
    BuiltCable,
    BuiltEnd,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPick,
    BuiltPin,
    BuiltPinAt,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRef,
    BuiltRow,
    BuiltSheet,
    BuiltStrip,
    BuiltStripTerminal,
    BuiltWire,
    odd_returns,
    sheet_pins,
)
from ferrule.declare import Location, Rail
from ferrule.grammar import And, Or
from ferrule.parts import Terminal
from ferrule.project import (
    Element,
    Endpoint,
    Lines,
    Point,
    PowerBlock,
    ShownGroup,
    Switched,
    WireBlock,
)

if TYPE_CHECKING:
    from ferrule.connect import Connection
    from ferrule.declare import Cable, Strip
    from ferrule.project import DeviceRec, SheetBlock
    from ferrule.resolve import Model, ModelWire


def sheet_numbers(
    sheets: list[SheetBlock],
) -> list[tuple[int, Literal["stated", "derived"]]]:
    """Return the number of each of *sheets*, and whether `number=` states it.

    A stated number is an anchor. Each sheet without `number=` takes one more
    than the sheet before it, in source order, so the sheets after
    `number=10` are 11, 12 and so on. If the first sheet has no
    `number=`, it is sheet 2, because sheet 1 is the drawing index. A derived number that
    another sheet has too is a `sheet-number` finding (`sheet_clash`).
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


class Drawing:
    """Reads the rows, strips, `.pin()` entries and cables of a resolved model into plain data."""

    def __init__(self, model: Model) -> None:
        self.model = model
        project = model.project
        col = model.collected
        self.numbered = sheet_numbers(project.sheets)
        self.numbers = {
            id(sheet): number
            for sheet, (number, _) in zip(project.sheets, self.numbered, strict=True)
        }
        # The nodes of each line that `as` names, by the Point's id.
        self.bound: dict[int, list[int]] = defaultdict(list)
        for point, node in col.bound:
            self.bound[id(point)].append(node)
        # The pins that a `.pin()` puts on each Point, as the wire list writes them.
        # A renderer draws the pins of a block with the block, so they are left out.
        self.pinned: dict[int, set[str]] = defaultdict(set)
        for decl in project.pin_decls:
            if isinstance(decl.target, Point) and decl.device.drawn_as != "block":
                for name in col.effective[id(decl)]:
                    self.pinned[id(decl.target)].add(model.text(col.pin(decl.device, name)))
        # The wires that end on each whole bank, by the id of the element that names it,
        # with the bank's node and the wire's index, in the order of `model.wires`. A wire of
        # a chain is read as the rows draw it too.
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
        # The number of the sheet of each device, by the device's id: the first sheet
        # whose show= lists it, else the first sheet whose rows name it (#130, #134), else
        # the first sheet whose show= lists one of its groups (#158).
        self.first: dict[int, int] = {}
        for sheet in project.sheets:
            for block in sheet.body:
                for el in _elements(block):
                    self.first.setdefault(id(el.device), self.numbers[id(sheet)])
        for sheet in project.sheets:
            for item in sheet.show:
                if isinstance(item, ShownGroup):
                    self.first.setdefault(id(item.rec), self.numbers[id(sheet)])
        for sheet in reversed(project.sheets):
            for item in sheet.show:
                if not isinstance(item, ShownGroup):
                    self.first[id(item)] = self.numbers[id(sheet)]
        self.wire_ids = wire_ids(model)
        self.askers = askers(model)
        # `lands` maps an element's id and a pin's node to the wire that a row or a `ret=`
        # draws to that pin. `joins` maps an `Or`'s id and the node at a branch's end to
        # the wire that joins that end. `named` maps a labelled supply output's node and
        # its name to the wire between them. Each value is an index in `model.wires`.
        self.lands: dict[tuple[int, int], int] = {}
        self.joins: dict[tuple[int, int], int] = {}
        self.named: dict[tuple[int, str], int] = {}
        for c, index in model.wire_of:
            if c.kind in ("row", "ret") and c.element is not None:
                self.lands.setdefault((id(c.element), c.b), index)
            elif c.kind == "or" and c.joins is not None:
                self.joins.setdefault((id(c.joins), c.a), index)
            elif c.kind == "supply":
                self.named.setdefault((c.a, col.nodes[c.b].text), index)
        # The ids of the `Or`s around the item that `item()` reads, outermost first.
        self.ors: list[int] = []

    def number(self, sheet: SheetBlock | None) -> int | None:
        """Return the number of *sheet*, or None for no sheet."""
        return None if sheet is None else self.numbers[id(sheet)]

    def block_sheet(self, rec: DeviceRec) -> int | None:
        """Return the number of the sheet that draws *rec* as a block.

        A sheet whose `show=` lists the block places it (decisions #134).
        Otherwise it is the first sheet, in source order, whose rows name one
        of the device's parts or pins (design §5, Milestone 6 plan). It is
        None for a device that is not a block, and for a block that neither
        places; `block_sheet` in checks/sheets.py reports that block.
        """
        return self.first.get(id(rec)) if rec.drawn_as == "block" else None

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
                            item=self.part(item.element)
                            if isinstance(item.element, Element)
                            else self.lines(item.element),
                            comment=item.comment,
                            file=item.where.file,
                            line=item.where.line,
                        )
                    )
                case other:
                    assert_never(other)
        return tuple(out)

    def row(self, block: WireBlock) -> BuiltRow:
        """Return the wire *block* as plain data."""
        return BuiltRow(
            items=tuple(self.item(item) for item in block.header),
            body=self.body(block.body),
            points=tuple(self.point(p) for p in block.points),
            pinned=tuple(sorted({pin for p in block.points for pin in self.pinned[id(p)]})),
            comment=block.comment,
            file=block.where.file,
            line=block.where.line,
        )

    def item(self, item: Rail | Point | Element | Lines | Or | And) -> BuiltItem:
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
                return BuiltBranches("and", tuple(self.item(each) for each in item.items))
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
        return BuiltPointRef(point.name, tuple(dict.fromkeys(i for i in ids if i is not None)))

    def point_id(self, node: int) -> str | None:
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
        if isinstance(named, Terminal) and named.bank and el.terminal is None:
            return self.bank(el, paths)
        if rec.named_on is not None and rec.shown_on is rec.named_on and part in rec.named_as:
            # The part of a block is drawn as the part of its host (decisions #79),
            # unless its labels clash and it stays under its own tag.
            rec, part = rec.named_on, rec.named_as[part]
        return BuiltPartRef(
            device=rec.tag,
            part=part,
            text=el.text,
            written=el.written,
            nc=el.nc,
            labels=el.labels,
            screw=el.screw,
            terminal=el.terminal,
            pins=tuple(
                tuple(
                    BuiltPinAt(
                        el.terminal or self.model.text(node),
                        self.point_id(node),
                        self.wire_to(el, node, el.labels[i] if i < len(el.labels) else None),
                    )
                    for node in path
                )
                for i, path in enumerate(paths)
            ),
        )

    def bank(self, el: Element, paths: list[tuple[int, ...]]) -> BuiltBankRef:
        """Return the bank that *el* names whole, with the wire and the terminal of each pick.

        The line draws the bank at the terminal of its first pick, or at
        the bank when it has none.
        """
        model = self.model
        nodes = {node for path in paths for node in path}
        picks = tuple(
            BuiltPick(model.end(wire, node), self.wire_ids[index])
            for wire, node, index in self.on_bank.get(id(el), ())
            if node in nodes
        )
        pins: list[tuple[BuiltPinAt, ...]] = []
        for path in paths:
            line: list[BuiltPinAt] = []
            for node in path:
                text = next((p.terminal for p in picks), model.text(node))
                # Only the terminal that the row's wire lands on has the wire.
                index = self.lands.get((id(el), node))
                landed = index is not None and model.end(model.wires[index], node) == text
                wire = self.wire_ids[index] if landed and index is not None else None
                line.append(BuiltPinAt(text, self.point_id(node), wire))
            pins.append(tuple(line))
        return BuiltBankRef(
            device=el.device.tag,
            part=el.part or "",
            text=el.text,
            written=el.written,
            labels=el.labels,
            pins=tuple(pins),
            picks=picks,
        )

    def wire_to(self, el: Element, node: int, label: str | None) -> str | None:
        """Return the id of the wire that the row draws to the pin *node* that *el* names.

        *label* is the name that the row writes on the pin's line, or None.
        """
        index = self.lands.get((id(el), node))
        if index is not None:
            return self.wire_ids[index]
        if label is not None:
            index = self.named.get((node, label))
            if index is not None:
                return self.wire_ids[index]
        return None

    def or_wires(
        self, item: Or
    ) -> tuple[tuple[tuple[str | None, ...], ...], tuple[int | None, ...]]:
        """Return `BuiltBranches.joins` and `BuiltBranches.leaves` for *item*.

        `item()` has pushed *item* onto `ors`. The wire that joins a
        branch's end can belong to an `Or` around *item*, when *item*'s ends
        on a line are separate terminals, or when *item* ends a branch of
        the `Or` around it.
        """
        col = self.model.collected
        ends = [col.branch_ends.get((id(item), k), []) for k in range(len(item.branches))]
        leaving = col.leaving.get(id(item), set())
        joins: list[tuple[str | None, ...]] = []
        leaves: list[int | None] = []
        for i in range(max((len(at) for at in ends), default=0)):
            seen: set[int] = set()
            wires: list[str | None] = []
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

    def join_point(self, line: int) -> str | None:
        """Return the id of the point that *line* of the innermost `Or` in `ors` joins on, or None.

        The collector states the node (`Collected.meets`). It is None when
        the build joins no end on the line.
        """
        meets = self.model.collected.meets.get(self.ors[-1], [])
        node = meets[line] if line < len(meets) else None
        return self.point_id(node) if node is not None else None

    def join_wire(self, node: int) -> str | None:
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
        model = self.model
        # The point of each separate terminal that the build picked for a bare strip.
        picked: dict[tuple[int, str], str | None] = {
            (id(pick.strip), str(pick.number)): self.point_id(node)
            for node, pick in model.picks.bare.items()
        }
        return [self.strip(strip, picked) for strip in model.project.strips]

    def strip(self, strip: Strip, picked: dict[tuple[int, str], str | None]) -> BuiltStrip:
        """Return *strip* with each of its terminals, left to right."""
        rec = strip._rec
        col = self.model.collected
        banks = {bank.name: bank for bank in strip._banks}
        terminals: list[BuiltStripTerminal] = []
        for name, part in rec.parts.items():
            point = self.point_id(col.pin(rec, name))
            if not (isinstance(part, Terminal) and part.bank):
                marking = part.pins[0].label or name
                if point is None:
                    point = picked.get((id(rec), marking))
                terminals.append(BuiltStripTerminal(marking, name, None, point))
            elif name in banks:
                terminals += [
                    BuiltStripTerminal(str(mark), name, name, point) for mark in banks[name].marks
                ]
        return BuiltStrip(
            tag=rec.tag,
            location=strip.location.name,
            terminals=tuple(terminals),
            combs=tuple(strip._combs),
            file=strip.where.file,
            line=strip.where.line,
        )


def _fits(node: int, at: str | None, other: int, other_at: str | None) -> bool:
    """Say whether one end of a connection can be the same end as another's.

    An end that names a bank whole, with no terminal, fits any terminal of the bank.
    """
    return node == other and (at is None or other_at is None or at == other_at)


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


def wire_ids(model: Model) -> list[str]:
    """Return the id of each wire of *model*, in the order of `model.wires`.

    `BuiltWire.id` says how the id is made. A wire's own connection is the
    first one that asks for it, so it depends on the order of the rows. The
    id reads it only where every connection that asks for the wire agrees.
    """
    # The directions in which the connections that ask for each wire draw it, and the
    # places in the file that ask for it.
    directions: dict[int, set[bool]] = defaultdict(set)
    places: dict[int, list[tuple[str, int]]] = defaultdict(list)
    for c, index in model.wire_of:
        wire = model.wires[index]
        drawn = wire.drawn or wire.connection
        forward = _fits(c.a, c.a_at, drawn.a, drawn.a_at) and _fits(
            c.b, c.b_at, drawn.b, drawn.b_at
        )
        backward = _fits(c.a, c.a_at, drawn.b, drawn.b_at) and _fits(
            c.b, c.b_at, drawn.a, drawn.a_at
        )
        if forward != backward:
            directions[index].add(forward)
        places[index].append((c.where.file, c.where.line))
    texts = []
    for index, wire in enumerate(model.wires):
        drawn = wire.drawn
        a, b = model.ends(wire) if drawn is None else (model.text(drawn.a), model.text(drawn.b))
        if False in directions[index]:
            # Two connections ask for the wire in opposite directions.
            a, b = sorted((a, b))
        texts.append(f"{a}>{b}")
    same: dict[str, list[int]] = defaultdict(list)
    for index, text in enumerate(texts):
        same[text].append(index)

    def order(index: int) -> tuple[bool, list[tuple[str, int]], int]:
        # The index decides only between two wires that agree on all the rest.
        wire = model.wires[index]
        where = wire.connection.where
        asked = sorted(places[index]) or [(where.file, where.line)]
        return (wire.connection.kind == "jumper", asked, index)

    ids = list(texts)
    for text, indexes in same.items():
        for n, index in enumerate(sorted(indexes, key=order)[1:], start=2):
            ids[index] = f"{text}#{n}"
    return ids


def _elements(item: PowerBlock | WireBlock | Endpoint) -> Iterator[Element]:
    """Yield every part that *item* and the blocks inside it name, in source order."""
    match item:
        case PowerBlock():
            for source in item.sources:
                yield from _named(source)
            if item.ret is not None:
                yield from _named(item.ret)
            for inner in item.body:
                yield from _elements(inner)
        case WireBlock():
            for each in item.header:
                yield from _named(each)
            for inner in item.body:
                yield from _elements(inner)
        case Endpoint():
            yield from _named(item.element)
        case other:
            assert_never(other)


def _named(item: Rail | Point | Element | Lines | Or | And) -> Iterator[Element]:
    """Yield the parts that one item of a header, a `power()` or an end names."""
    match item:
        case Element():
            yield item
        case Lines():
            yield from item.places
        case Or():
            for branch in item.branches:
                yield from _named(branch)
        case And():
            for each in item.items:
                yield from _named(each)
        case Rail() | Point():
            return
        case other:
            assert_never(other)


def built_cables(cables: list[Cable]) -> list[BuiltCable]:
    """Return each of *cables*, in the order of their declarations."""
    out = []
    for cable in cables:
        ends = cable.ends
        link = ends is not None and not isinstance(ends[0], Location)
        out.append(
            BuiltCable(
                tag=cable.tag,
                description=cable.description,
                link=link,
                ends=None if ends is None else (_end(ends[0]), _end(ends[1])),
                cores=tuple(pin.text for pin in cable._rec.pins.values()),
                shield=None if cable.shield is None else cable.shield.name,
                file=cable.where.file,
                line=cable.where.line,
            )
        )
    return out


def _end(end: Location | Element) -> str:
    """Return how `BuiltCable.ends` writes one end: a location's name, or a port as `TAG.part`."""
    if isinstance(end, Location):
        return end.name
    return f"{end.device.tag}.{end.part}"


def drawn_on(built: BuiltProject) -> list[BuiltWire]:
    """Return the wires of *built* with the sheets that draw each one (`BuiltWire.sheets`).

    A row's wire is drawn on its sheet. A sheet draws each wire with an end
    at a pin of a device that it draws (`sheet_pins`), so the wire that
    leaves a row whose `as` name a block of another sheet starts from is
    on both sheets, and a wire that only a declaration asks for, such as
    one at the Return pin of a load, is on the sheet that draws the pin. A
    terminal or a core can stand on several sheets, each of which draws
    only its own wires to it, so it counts only as a contact of an odd
    return (decisions #166). The wire into each contact of an odd return is
    drawn by a load of its Return pin, so it is on the sheets that draw
    the pin, though a row of another sheet names the contact too. A stub or the figure of a block is not a
    row: a wire to an earth pin or to a Return pin that no part holds is
    on no sheet by that pin (decisions #175). A bar is drawn on each sheet
    that draws the terminal that it runs into and a wire to it: from the
    cell of the terminal before, or from a name of it (decisions #198).
    """
    drawn = sheet_pins(built)
    screws = {strip.tag for strip in built.strips} | {cable.tag for cable in built.cables}
    switched = odd_returns(built)
    contacts = {
        pin.pin
        for chain in switched.values()
        for ref in chain.contacts
        for line in ref.pins
        for pin in line
    }
    # The wire into each contact of an odd return is drawn by a load of the Return pin, on the
    # sheets that draw the pin, though another row draws the contact too.
    chained: dict[str, set[int]] = defaultdict(set)
    for pin, chain in switched.items():
        for ref in chain.contacts:
            into = ref.pins[0] if ref.pins else ()
            if into and into[0].wire is not None:
                chained[into[0].wire] |= {n for n, pins in drawn.items() if pin in pins}
    earth = {rail.name for rail in built.rails if rail.earth}
    stubbed = {
        f"{device.tag}:{pin}"
        for device in built.devices
        for pin in (
            *device.returns,
            *(
                pin
                for entry in device.pinned
                if isinstance(entry.target, BuiltRailRef) and entry.target.name in earth
                for pin in entry.pins
            ),
        )
    }
    on: dict[str, set[int]] = defaultdict(set)
    for wire in built.wires:
        if wire.sheet is not None:
            on[wire.id].add(wire.sheet)
        ends = set(wire.drawn or (wire.start, wire.end))
        if wire.id in chained:
            on[wire.id] |= chained[wire.id]
            continue
        if wire.kind == "bar" or ends & stubbed:
            continue
        ends = {end for end in ends if end.partition(":")[0] not in screws or end in contacts}
        on[wire.id].update(number for number, pins in drawn.items() if ends & pins)
    # A bar is drawn on each sheet that draws a wire to the terminal that it runs into, since a
    # line from a bank on a sheet starts at the bar into the sheet's first terminal of it. The
    # sheet draws the terminal: its row draws the wire, or it draws the terminal's pin.
    into: dict[str, set[int]] = defaultdict(set)
    for wire in built.wires:
        if wire.kind != "bar":
            for end in (wire.start, wire.end):
                into[end] |= {n for n in on[wire.id] if n == wire.sheet or end in drawn[n]}
    for wire in built.wires:
        if wire.kind == "bar":
            on[wire.id] = set(into[wire.end])
    return [replace(wire, sheets=tuple(sorted(on[wire.id]))) for wire in built.wires]
