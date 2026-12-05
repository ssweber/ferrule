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
from typing import TYPE_CHECKING, Literal, assert_never

from ferrule.built import (
    BuiltBranches,
    BuiltCable,
    BuiltEnd,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPin,
    BuiltPinAt,
    BuiltPointRef,
    BuiltPower,
    BuiltRailRef,
    BuiltRow,
    BuiltSheet,
    BuiltStrip,
    BuiltStripTerminal,
)
from ferrule.declare import Location, Rail
from ferrule.grammar import And, Or
from ferrule.parts import Terminal
from ferrule.project import Element, Endpoint, Lines, Point, PowerBlock, WireBlock

if TYPE_CHECKING:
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
        # with the bank's node, in the order of `model.wires`. A wire of a chain is read
        # as the rows draw it too.
        self.on_bank: dict[int, list[tuple[ModelWire, int]]] = defaultdict(list)
        for wire in model.wires:
            ends = dict.fromkeys(
                (id(by), node)
                for c in (wire.connection, wire.drawn)
                if c is not None
                for node, by in ((c.a, c.a_by), (c.b, c.b_by))
                if by is not None
            )
            for key, node in ends:
                self.on_bank[key].append((wire, node))
        # The number of the sheet of each device, by the device's id: the first sheet
        # whose show= lists it, else the first sheet whose rows name it (#130, #134).
        self.first: dict[int, int] = {}
        for sheet in project.sheets:
            for block in sheet.body:
                for el in _elements(block):
                    self.first.setdefault(id(el.device), self.numbers[id(sheet)])
        for sheet in reversed(project.sheets):
            for item in sheet.show:
                self.first[id(item)] = self.numbers[id(sheet)]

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
                return BuiltBranches("or", tuple(self.item(branch) for branch in item.branches))
            case And():
                return BuiltBranches("and", tuple(self.item(each) for each in item.items))
            case Rail() | Point() | Element():
                return self.target(item)
            case other:
                assert_never(other)

    def target(self, item: Rail | Point | Element) -> BuiltRailRef | BuiltPointRef | BuiltPartRef:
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

    def part(self, el: Element) -> BuiltPartRef:
        """Return the part that *el* names, with the pins and points of each of its lines."""
        paths = self.model.collected.paths.get(id(el), [])
        return BuiltPartRef(
            device=el.device.tag,
            part=el.part,
            text=el.text,
            written=el.written,
            nc=el.nc,
            labels=el.labels,
            screw=el.screw,
            terminal=el.terminal,
            pins=tuple(
                tuple(
                    BuiltPinAt(text, self.point_id(node))
                    for node in path
                    for text in self.pin_texts(el, node)
                )
                for path in paths
            ),
        )

    def pin_texts(self, el: Element, node: int) -> list[str]:
        """Return how the wire list writes the pin *node* that *el* names.

        A bank named whole is written as the wire list writes each wire that
        *el* lands on it or starts from it: the terminal that the build
        picked for the wire, or the bank when the wire got none. Each text is
        listed once, in the order of the wires. A bank with no wire is
        written as the bank.
        """
        model = self.model
        if el.terminal is not None:
            return [el.terminal]
        texts = [model.end(wire, end) for wire, end in self.on_bank.get(id(el), ()) if end == node]
        return list(dict.fromkeys(texts)) or [model.text(node)]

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
                target=None if decl.target is None else self.target(decl.target),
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
