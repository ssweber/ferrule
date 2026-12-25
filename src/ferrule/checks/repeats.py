"""The check on a row that the drawing has twice."""

from __future__ import annotations

from collections.abc import Hashable, Sequence

from ferrule.findings import Finding, Where, finding
from ferrule.grammar import And, Or
from ferrule.parts import Terminal, Through
from ferrule.project import (
    Element,
    Endpoint,
    Ground,
    Lines,
    PowerBlock,
    Windows,
    WireBlock,
)
from ferrule.resolve import Model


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

    def walk(
        items: Sequence[PowerBlock | WireBlock | Endpoint], path: tuple[Hashable, ...]
    ) -> None:
        for item in items:
            if not isinstance(item, Endpoint):
                walk(item.body, path + _block(item))
            elif not _told(model, item):
                rows.setdefault((*path, item.verb, item.comment, _key(item.element)), []).append(
                    item
                )

    for sheet in model.project.sheets:
        walk(sheet.body, ())
    found = []
    for same in rows.values():
        first, *others = sorted(same, key=lambda row: _spot(row.where))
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


def _spot(where: Where) -> tuple[str, int, int]:
    return where.file, where.line, where.col
