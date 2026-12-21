"""The terminal faults that the pages of some test drawings have, each with the issue that it waits on.

The check of the terminal symbols (`ferrule.grid.nets`) finds them, and
main drew the same pages before the check. A test of such a drawing
asserts the exact fault in each style that shows it. `allowing()` then
holds the drawing to every other rule. When an issue is fixed, the
assertion of its fault fails, and the entry to remove is here.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

import pytest
from return_shapes import RETURNS

from ferrule.built import BuiltProject, BuiltSheet
from ferrule.grid import nets
from ferrule.grid.cells import Grid
from ferrule.grid.page import package
from ferrule.ids import NodeId
from ferrule.style import Style

Known = tuple[str, str]
"""A fault as its kind and its text."""

_OTHER_TERMINAL = "issue #295: the line of a row runs from another terminal of the bar"
_TWICE = "issue #296: two symbols draw the end of one wire"
_BANK = "issue #245: a feed draws a symbol of the bank"
_EVERY = frozenset({"us", "iec", "iec-level"})

BANK_FAULTS: dict[str, tuple[str, frozenset[str], Known]] = {
    **{
        f"{count} terminals, a row over an Or, the feed {feed}": (
            _OTHER_TERMINAL,
            _EVERY,
            ("undrawn", "TB:2, the end of TB:2>LS3:13"),
        )
        for count in (4, 8)
        for feed in ("above", "at the first terminal", "on a later sheet", "on an earlier sheet")
    },
    "bank, sensors that return to terminals": (
        _OTHER_TERMINAL,
        frozenset({"us", "iec-level"}),
        ("undrawn", "TB:8, the end of TB:8>PX3:BU"),
    ),
    "4 terminals, an Or over a row, the feed above": (
        _TWICE,
        _EVERY,
        ("twice", "TB:6, the end of P>TB:6 drawn 2 times"),
    ),
    "bank, a branch behind a switch, below a block from the bank": (
        _TWICE,
        _EVERY,
        ("twice", "TB:1, the end of P>TB:1 drawn 2 times"),
    ),
    "bank, a terminal with a feed of its own on another sheet": (
        _BANK,
        _EVERY,
        ("unplaced", "TB:A"),
    ),
}
"""The drawings of `tests/bank_shapes.py` with a known fault: its issue, the styles of `ways.STYLES` that show it, and the fault."""

RETURN_FAULTS: dict[str, tuple[str, Known]] = {
    "a stub of a nested ret= on the bank of an outer ret=": (
        "issue #295: the line of a stub runs from another terminal of the bank",
        ("undrawn", "TB:42, the end of TB:42>PX1:BU"),
    ),
    "a stub and another load of a nested ret= on the bank of an outer ret=": (
        "issue #295: the line of a stub runs from another terminal of the bank",
        ("undrawn", "TB:42, the end of TB:42>PX1:BU"),
    ),
    "a stub of another block on the terminal of ret=, after loads on the bank": (
        "issue #295: the line of a stub runs from another terminal of the bank",
        ("undrawn", "TB:43, the end of TB:43>PX1:BU"),
    ),
}
"""The drawings of `tests/return_shapes.py` with a known fault: its issue and the fault.

Every style shows the fault but the iec preset with its foot rail. Those
pages draw a rail name that gives the terminal.
"""


def faults(built: BuiltProject, style: Style) -> list[Known]:
    """Return each fault of the final pages of *built* in *style*, and each `wire-not-drawn` message.

    A build with an error gets no fault, as it gets no `page-mismatch`
    (`ferrule.grid.mismatch`).
    """
    found = package(built, style)
    out = [("wire-not-drawn", f.message) for f in found.findings if f.code == "wire-not-drawn"]
    if any(f.level == "error" for f in built.findings):
        return out
    for sheet in built.sheets:
        pages = [page.placed.grid for page in found.pages if page.number == sheet.number]
        if pages:
            out += [(f.kind, f.text) for f in nets.check_pages(pages, built, sheet)]
    return out


def allowing(monkeypatch: pytest.MonkeyPatch, known: Collection[Known]) -> None:
    """Make the check of the terminal symbols leave out the faults *known*, for one test."""
    real = nets._terminals

    def terminals(
        pages: Sequence[Grid], built: BuiltProject, sheet: BuiltSheet, named: Collection[NodeId]
    ) -> list[nets.Fault]:
        return [f for f in real(pages, built, sheet, named) if (f.kind, f.text) not in known]

    monkeypatch.setattr(nets, "_terminals", terminals)


def allowing_return(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    """Leave out the known fault of the drawing *text* of `RETURNS`, if `RETURN_FAULTS` lists one."""
    known = {RETURNS[name]: fault for name, (_, fault) in RETURN_FAULTS.items()}
    allowing(monkeypatch, [known[text]] if text in known else [])
