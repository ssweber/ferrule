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
    """Warn about each nested `power()` with a line that the blocks around it don't carry.

    A block carries the points of its sources, of its `ret=` and of the
    parts that its rows name. A row that ends on the supply of a device also
    carries what the device puts out, such as 24vdc of a power supply
    (`_carried`). A nested block that taps a block around it, at any depth,
    is part of that block's circuit, so its rows count too. The order of the
    rows makes no difference (decisions #201).

    A sheet-level block has no finding while another finding covers a line or
    a part in it, because the build can't tell what the block carries.

    A block moved to the sheet's level as the hint says takes its nested
    blocks with it. One of them that tapped only the old outer block then has
    a warning of its own.
    """
    covered = model.unresolved | unfed_terminals(model) | {screw.node for screw in model.unfed}
    return [
        found
        for sheet in model.project.sheets
        for top in sheet.body
        for found in _untapped(model, top, covered)
    ]


def _untapped(model: Model, top: PowerBlock, covered: set[int]) -> list[Finding]:
    """Return a finding for each block in *top*, at any depth, that taps no block around it."""
    nested = list(_nested(top, ()))
    if not nested:
        return []
    own: dict[int, set[int]] = {}
    for block in (top, *(block for block, _ in nested)):
        carried = _carried(model, block)
        if carried is None or not carried.isdisjoint(covered):
            return []
        own[id(block)] = carried
    circuits = {key: set(held) for key, held in own.items()}
    # A block can tap what a row of a later block carries, so go on until nothing changes.
    more = True
    while more:
        more = False
        for block, around in nested:
            for outer in around:
                held = circuits[id(outer)]
                if not own[id(block)] <= held and not _apart(model, block, held):
                    held |= own[id(block)]
                    more = True
    found = []
    for block, around in nested:
        apart = _apart(model, block, set().union(*(circuits[id(outer)] for outer in around)))
        if apart:
            found.append(_finding(model, block, around, apart))
    return found


def _apart(model: Model, block: PowerBlock, held: set[int]) -> list[str]:
    """Return the text of each source of *block* with a line that is on no point in *held*."""
    texts = []
    for source, lines in zip(block.sources, model.collected.begins[id(block)], strict=True):
        places = source.places if isinstance(source, Lines) else [source]
        if len(places) == len(lines):
            each = [(place, [line]) for place, line in zip(places, lines, strict=True)]
        else:
            each = [(source, lines)]
        for place, starts in each:
            if any(line is not None and not _on(model, line, held) for line in starts):
                texts.append(_text(place))
    return texts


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
    not resolve a line or a part, or left out a row, because a finding then
    says so.
    """
    col = model.collected
    begun = col.begun(block)
    held = {int(line) for line in begun if line is not None}
    blocks: list[PowerBlock | WireBlock] = [block]
    named: list[object] = [] if block.ret is None else [block.ret]

    def rows(body: Sequence[PowerBlock | WireBlock | Endpoint]) -> None:
        for item in body:
            if isinstance(item, WireBlock):
                named.extend(item.header)
                blocks.append(item)
                rows(item.body)
            elif isinstance(item, Endpoint):
                named.append(item.element)
                if item.verb == "load" and isinstance(item.element, Element):
                    rec = item.element.device
                    for part in rec.parts.values():
                        if part.role == "Source":
                            held.update(col.pin(rec, name) for name in part.pin_names)

    rows(block.body)
    known = len(held) > 0 and None not in begun and model.project.lost_rows.isdisjoint(blocks)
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


def _finding(model: Model, block: PowerBlock, around: _Around, apart: list[str]) -> Finding:
    """Return the finding for *block*, whose sources *apart* the blocks *around* it don't carry."""
    call = ", ".join(_text(source) for source in block.sources)
    note = ""
    outer = model.collected.ret_block((block, *around))
    if outer is not None and outer.ret is not None:
        ret = f"ret={_text(outer.ret)}"
        # `power()` of several lines takes no `ret=`, and has the finding `ret-lines`.
        if len(model.collected.begun(block)) == 1:
            call += f", {ret}"
        if outer is not block:
            note = f". The block around it has {ret}, so write that ret= too"
    verb = "starts" if len(apart) == 1 else "start"
    return finding(
        "not-tapped",
        site(
            block.where, f"{joined(apart)} {verb} a circuit that the block around it doesn't feed"
        ),
        hint=f"give it a block of its own at the sheet's level{note}: with power({call}): ...",
        level="warning",
    )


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
