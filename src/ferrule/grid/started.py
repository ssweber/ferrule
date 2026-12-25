"""Take the sources out of each `power()` block that starts no line.

With `with power(TB[1], ret=DC0): ...` nothing starts at TB:1. A name, an
arrow or a symbol of TB:1 with no line would tell a reader that something
connects there. So the page leaves it out. The composer and the check of
`ferrule.grid.nets` both read the build through `started()`, so neither of
them works out by itself whether a source has a line.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import replace
from typing import Any

from ferrule.built import (
    BuiltBankRef,
    BuiltBranches,
    BuiltEnd,
    BuiltItem,
    BuiltPlace,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRow,
    BuiltWire,
    cutting,
    part_refs,
)
from ferrule.ids import BankId, WireId

_Body = BuiltPower | BuiltRow | BuiltEnd


def started(built: BuiltProject) -> BuiltProject:
    """Return *built* with no source on each block that starts no line.

    A block starts no line when `starts_nothing()` finds it, unless a block
    directly in it starts at the same sources. The line of the outer block
    then goes on into the inner one.

    A block that holds only other blocks goes, and they stand in its place.
    It stays without its sources when a row in it starts at names, when it
    has a `comment()`, or when it has a `ret=` and a block in it has none.
    In the last case, the page keeps a blank track for it.

    A `power()` call that names an output of a supply asks for the wire from
    the output to its name. When the block starts no line, the call no longer
    puts that wire on the sheet (`BuiltWire.places`).
    """
    idle: set[int] = set()

    def without(items: Sequence[_Body]) -> tuple[Any, ...]:
        found: list[_Body] = []
        for item in items:
            if isinstance(item, BuiltEnd):
                found.append(item)
                continue
            new = replace(item, body=without(item.body))
            if isinstance(new, BuiltPower) and new.sources and starts_nothing(new):
                inner = {
                    start
                    for each in new.body
                    if isinstance(each, BuiltPower)
                    for start in _starts(each)
                }
                if not _starts(new) <= inner:
                    idle.add(id(item))
                    new = replace(new, sources=())
                    if not new.comment and all(
                        isinstance(each, BuiltPower) and (each.ret or not new.ret)
                        for each in new.body
                    ):
                        found += new.body
                        continue
            found.append(new)
        return tuple(found)

    sheets = [replace(sheet, blocks=without(sheet.blocks)) for sheet in built.sheets]
    if not idle:
        return built
    named: dict[bool, set[tuple[WireId, BuiltPlace]]] = {True: set(), False: set()}
    for sheet in built.sheets:
        for block in _powers(sheet.blocks):
            at = BuiltPlace("row", sheet.number, block.file, block.line)
            refs = [ref for source in block.sources for ref in part_refs(source)]
            wires = {pin.wire for ref in refs for line in ref.pins for pin in line}
            named[id(block) in idle] |= {(wire, at) for wire in wires if wire is not None}
    # Two blocks can stand on one line of the file.
    lost = named[True] - named[False]

    def places(wire: BuiltWire) -> tuple[tuple[BuiltPlace, ...], tuple[BuiltPlace, ...]]:
        one, two = wire.places
        return (
            tuple(place for place in one if (wire.id, place) not in lost),
            tuple(place for place in two if (wire.id, place) not in lost),
        )

    wires = [replace(wire, places=places(wire)) for wire in built.wires] if lost else built.wires
    return replace(built, wires=wires, sheets=sheets)


def _starts(block: BuiltPower) -> set[object]:
    """Return what the lines of *block* start at: a rail, the name of a row, a bank or a pin."""
    found: set[object] = set()
    for source in block.sources:
        if isinstance(source, BuiltRailRef | BuiltPointRef):
            found.add(source)
        for ref in part_refs(source):
            if isinstance(ref, BuiltBankRef):
                # The build picks the terminal, which can differ from block to block.
                found.add(BankId(ref.device, ref.part))
            else:
                found |= {line[-1].pin for line in ref.pins if line}
    return found


def starts_nothing(block: BuiltPower) -> bool:
    """Say whether no row and no end starts at the source of *block*.

    That is so when the block holds only other blocks, and rows that start
    at names, such as `wire(Or(X1, X2))`. A row in the block starts at the
    names and not at the source of the block. An empty block starts nothing.
    A row that starts at one name outside an `Or` is an error of the build.
    It does not count here.
    """

    def named(item: BuiltItem) -> bool:
        if isinstance(item, BuiltBranches):
            first = item.items if item.kind == "or" else cutting(item.items)[:1]
            return bool(first) and all(map(named, first))
        return isinstance(item, BuiltPointRef)

    return all(
        isinstance(each, BuiltPower)
        or (
            isinstance(each, BuiltRow)
            and any(
                isinstance(item, BuiltBranches) and named(item) for item in cutting(each.items)[:1]
            )
        )
        for each in block.body
    )


def _powers(items: Sequence[_Body]) -> Iterator[BuiltPower]:
    """Yield each block in *items*, at any depth."""
    for item in items:
        if isinstance(item, BuiltPower):
            yield item
        if not isinstance(item, BuiltEnd):
            yield from _powers(item.body)
