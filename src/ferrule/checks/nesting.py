"""The check on a `power()` block inside another: whether it starts from the circuit around it."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from itertools import chain

from ferrule.checks._common import joined
from ferrule.checks.strips import unfed_terminals
from ferrule.declare import Rail
from ferrule.findings import Finding, finding, site
from ferrule.grammar import And, Or
from ferrule.project import Element, Endpoint, Lines, Point, PowerBlock, WireBlock, py_name
from ferrule.resolve import Model

_Around = tuple[PowerBlock, ...]
"""The blocks around a nested `power()`, innermost first."""


def not_tapped(model: Model) -> list[Finding]:
    """Warn about each nested `power()` with a line that the block around it doesn't carry.

    The blocks around it, and the rows in them, carry the points of their
    sources, of their `ret=` and of the parts that they name. A row that ends
    on the supply of a device also carries what the device puts out, such as
    24vdc of a power supply (`_carried`). A nested block that taps these
    points is part of the circuit, so its rows count too. The order of the
    rows makes no difference (decisions #201).

    There is no finding for a block when another finding covers one of its
    lines, or a part that the blocks around it name.
    """
    return [
        found
        for sheet in model.project.sheets
        for top in sheet.body
        for found in _untapped(model, top)
    ]


def _untapped(model: Model, top: PowerBlock) -> list[Finding]:
    """Return a finding for each block in *top*, at any depth, that taps no circuit around it."""
    nested = list(_nested(top, ()))
    if not nested:
        return []
    covered = model.unresolved | unfed_terminals(model) | {screw.node for screw in model.unfed}
    own = {id(block): _carried(model, block) for block in (top, *(b for b, _ in nested))}
    taps: set[int] = set()

    def carries(block: PowerBlock) -> set[int] | None:
        """Return the points of *block* and of the blocks in it that tap it, or None (`_carried`)."""
        found = own[id(block)]
        for inner in _powers(block.body):
            if found is not None and id(inner) in taps:
                more = carries(inner)
                found = None if more is None else found | more
        return found

    def apart(block: PowerBlock, around: _Around) -> list[int]:
        """Return the places, among the lines of *block*, of those that *around* doesn't carry."""
        lines = model.collected.begins[id(block)]
        held: set[int] = set()
        for outer in around:
            points = carries(outer)
            if points is None:
                return []
            held |= points
        if any(line is None or int(line) in covered for line in lines):
            return []
        return [
            i for i, line in enumerate(lines) if line is not None and not _on(model, line, held)
        ]

    # A block can tap what a row of a later block carries, so go on until nothing changes.
    more = True
    while more:
        found = {id(b) for b, around in nested if id(b) not in taps and not apart(b, around)}
        more = bool(found)
        taps |= found
    return [
        _finding(model, block, around, apart(block, around))
        for block, around in nested
        if id(block) not in taps
    ]


def _on(model: Model, line: int, held: set[int]) -> bool:
    """Say whether *line* is a node in *held*, or on the point of one."""
    point = model.point_of.get(int(line))
    if point is None:
        return int(line) in held
    return not held.isdisjoint(model.points[point].nodes)


def _powers(body: Sequence[PowerBlock | WireBlock | Endpoint]) -> Iterator[PowerBlock]:
    """Yield each `power()` in *body* that no other `power()` in it holds."""
    for item in body:
        if isinstance(item, PowerBlock):
            yield item
        elif isinstance(item, WireBlock):
            yield from _powers(item.body)


def _nested(block: PowerBlock, around: _Around) -> Iterator[tuple[PowerBlock, _Around]]:
    """Yield each `power()` in *block*, at any depth, with the blocks around it."""
    for inner in _powers(block.body):
        yield inner, (block, *around)
        yield from _nested(inner, (block, *around))


def _carried(model: Model, block: PowerBlock) -> set[int] | None:
    """Return the nodes that *block* and its rows name, without the `power()` blocks in it.

    A row that ends on a device with `load()` feeds the device's Source
    parts, so it carries their pins. The result is None when the build could
    not resolve a line or a part, because a finding then says so.
    """
    col = model.collected
    begins = col.begins[id(block)]
    held = {int(line) for line in begins if line is not None}
    known = len(held) > 0 and None not in begins
    named: list[object] = [] if block.ret is None else [block.ret]

    def rows(body: Sequence[PowerBlock | WireBlock | Endpoint]) -> None:
        for item in body:
            if isinstance(item, WireBlock):
                named.extend(item.header)
                rows(item.body)
            elif isinstance(item, Endpoint):
                named.append(item.element)
                if item.verb == "load" and isinstance(item.element, Element):
                    rec = item.element.device
                    for part in rec.parts.values():
                        if part.role == "Source":
                            held.update(col.pin(rec, name) for name in part.pin_names)

    rows(block.body)
    while named:
        item = named.pop()
        match item:
            case Or():
                named.extend(item.branches)
            case And():
                named.extend(item.items)
            case Lines():
                named.extend(item.places)
            case Rail():
                held.update(node.index for node in col.nodes if node.rail is item)
            case Point():
                held.update(node for point, node in col.bound if point is item)
            case Element() if id(item) in col.paths:
                held.update(chain.from_iterable(col.paths[id(item)]))
            case Element() if item is not block.ret:
                known = False
            case _:
                # A `ret=` that no load uses is on no wire, so the build does not resolve it.
                pass
    return held if known else None


def _finding(model: Model, block: PowerBlock, around: _Around, apart: list[int]) -> Finding:
    """Return the finding for *block*, whose lines *apart* the blocks *around* it don't carry."""
    sources = [
        place
        for source in block.sources
        for place in (source.places if isinstance(source, Lines) else [source])
    ]
    texts = [_text(source) for source in sources]
    if len(texts) == len(model.collected.begins[id(block)]):
        texts = [texts[i] for i in apart]
    verb = "starts" if len(texts) == 1 else "start"
    call = ", ".join(_text(source) for source in block.sources)
    note = ""
    if len(model.collected.begins[id(block)]) == 1:
        ret = _ret(model, (block, *around))
        if ret is not None and ret.ret is not None:
            call += f", ret={_text(ret.ret)}"
            if ret is not block:
                note = (
                    f". It uses ret={_text(ret.ret)} of the block around it, so write that ret= too"
                )
    return finding(
        "not-tapped",
        site(
            block.where, f"{joined(texts)} {verb} a circuit that the block around it doesn't feed"
        ),
        hint=f"give it a block of its own at the sheet's level: with power({call}): ...{note}",
        level="warning",
    )


def _ret(model: Model, blocks: _Around) -> PowerBlock | None:
    """Return the block in *blocks*, innermost first, whose `ret=` the first of them uses."""
    for block in blocks:
        if block.ret_at is not None:
            return block
        if len(model.collected.begins[id(block)]) != 1:
            return None
    return None


def _text(source: Rail | Point | Element | Lines) -> str:
    """Return *source* as a `power()` writes it, such as `DC_24V` or `TB1[2]`."""
    match source:
        case Rail():
            return py_name(source.name)
        case Point():
            return source.name or "NAME"
        case Lines():
            return f"({', '.join(_text(place) for place in source.places)})"
        case _:
            return source.written or source.text
