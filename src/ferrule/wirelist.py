"""The from-to wire list: one row per wire of the built project."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from ferrule.built import BuiltProject, BuiltWire
from ferrule.ids import PinId
from ferrule.tables import csv_text

if TYPE_CHECKING:
    from ferrule.grid.cells import Port
    from ferrule.grid.page import Package, Page
    from ferrule.ids import NodeId, WireId

COLUMNS = ("Wire", "From", "To", "Color", "Gauge", "Kind", "Sheet", "Source")


class Row(NamedTuple):
    """One wire of the list, with the text of each cell. The fields are in the order of `COLUMNS`."""

    number: str
    start: str
    end: str
    color: str
    gauge: str
    kind: str
    page: str
    source: str


def wire_list(built: BuiltProject, pages: Package | None = None) -> list[Row]:
    """Return a row for each wire of *built*, in the order of `built.wires`.

    The wires of the rows come first, in source order. The wires that a
    block's `ret=` adds come next, in the order of their rows. The wires
    from declarations come last. A row holds the wire number, its two ends,
    its color, its gauge, its kind, the page that prints its number, and the
    `file:line` of the row that asks for it. The color is empty when the
    build can't tell it. The gauge and the kind are empty when the drawing
    states none. A wire on a core of a cable has the size that the cable's
    class states. A wire that `ret=` adds has the line that writes `ret=`.
    The jumper bars of the banks are parts, not wires, so the list leaves
    them out.

    With *pages*, the package of *built*, the page is the one that
    `wire_pages()` returns, such as 4.1. Without it, or for a wire that no
    page draws, the page is the number of the sheet of the row that asks
    for the wire, such as 4. A wire that only a declaration asks for has no
    sheet, and its page is then "".
    """
    drawn = wire_pages(built, pages) if pages is not None else {}
    return [
        Row(
            wire.number or "",
            str(wire.start),
            str(wire.end),
            wire.color or "",
            wire.gauge or "",
            wire.wire_kind or "",
            drawn.get(wire.id) or ("" if wire.sheet is None else str(wire.sheet)),
            f"{Path(wire.file).name}:{wire.line}",
        )
        for wire in built.wires
        if wire.kind != "bar"
    ]


def wire_pages(built: BuiltProject, pages: Package) -> dict[WireId, str]:
    """Return the label of the page of each wire of *built*, such as "4.1", by the wire's id.

    The page is the page of the wire's sheet that prints the wire's
    number: the first page with a port that the composer marked as the
    pin that the wire runs into (`Port.wire`). A sheet that a cut made into
    pages can draw a wire in pieces. A wire from a rail, for one, runs down
    the rail from the first page and reaches its pin on a later page,
    which prints its number. A wire that only a declaration asks for has
    no sheet. Its page is found the same way among all the pages.

    When no page prints the number, the page is a page that carries the
    wire: a line, a port, a name or a stub that the composer marked with
    the wire's id. For a wire that only a declaration asks for, a page
    also counts when one of its figures draws an end of the wire with a
    stub, such as the 0 V terminal of a PLC. Of all these pages, the
    function picks the one whose ports hold the most of the wire's ends as
    pins. Among equal pages, one with such a figure comes first. Then comes
    the page whose ports hold the most of the ends as names, and then the
    first page. So the page that draws the PLC comes before a page that has
    only the name of its supply rail. A wire that no page draws has no
    entry.
    """
    drawn = [_drawn(page) for page in pages.pages]
    found: dict[WireId, str] = {}
    for wire in built.wires:
        ends = {wire.start, wire.end}
        sheet = [d for d in drawn if wire.sheet is None or d.page.number == wire.sheet]
        printed = next((d.page for d in sheet if wire.id in d.printed), None)
        if printed is not None:
            found[wire.id] = printed.label
            continue
        on = []
        for i, d in enumerate(sheet):
            figured = wire.sheet is None and _figured(d.page, wire)
            if figured or wire.id in d.carried:
                on.append((len(ends & d.pins), figured, len(ends & d.names), -i, d.page.label))
        if on:
            found[wire.id] = max(on)[-1]
    return found


class _Drawn(NamedTuple):
    """What a page draws.

    `carried` holds the ids of the wires that the page carries, and
    `printed` the ids of the wires that run into a pin on it. `pins` and
    `names` hold the pins and names of its ports.
    """

    page: Page
    carried: set[WireId]
    printed: set[WireId]
    pins: set[NodeId]
    names: set[NodeId]


def _drawn(page: Page) -> _Drawn:
    """Return the wires that *page* carries and prints, and the pins and names of its ports.

    A cell's links and ports carry a wire, and so do a glyph and a stub
    that the composer marked with it. A port prints the number of the wire
    that runs into its pin (`Port.wire`).
    """
    grid = page.placed.grid
    drawn = _Drawn(page, set(), set(), set(), set())
    ports: list[Port] = []
    for cell in grid.cells.values():
        for link in (cell.east, cell.south):
            if link is not None:
                drawn.carried.update(link.wires)
        ports.extend(cell.ports)
    for stub in grid.stubs:
        if stub.wire is not None:
            drawn.carried.add(stub.wire)
        ports.extend((*stub.pins, stub.to))
    for port in ports:
        drawn.carried.update(port.wires)
        if port.wire is not None:
            drawn.carried.add(port.wire)
            drawn.printed.add(port.wire)
        if port.pin is not None:
            drawn.pins.add(port.pin)
        drawn.names.update(port.names)
    drawn.carried.update(g.wire for g in grid.glyphs if g.wire is not None)
    return drawn


def _figured(page: Page, wire: BuiltWire) -> bool:
    """Say whether a figure of *page* draws an end of *wire* with a stub to its point."""
    return any(
        PinId(figure.device, terminal.pin) in (wire.start, wire.end)
        for figure in page.figures
        for terminal in figure.terminals
        if terminal.point is not None
    )


def wire_list_csv(built: BuiltProject, pages: Package | None = None) -> str:
    """Return the wire list of *built* as CSV text with a header row.

    *pages* is as for `wire_list()`. When the build found errors, a row of
    one cell comes before the header. It says that the list is not clean
    and counts the errors.
    """
    return csv_text(built, COLUMNS, wire_list(built, pages))
