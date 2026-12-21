"""The terminal faults that the pages of some test drawings have, each with the issue that it waits on.

The check of the terminal symbols (`ferrule.grid.nets`) finds them. A
test of such a drawing asserts the exact fault in each style that shows
it, and no other fault. When an issue is fixed, the assertion of its
fault fails, and the entry to remove is here.
"""

from __future__ import annotations

from ferrule.built import BuiltProject
from ferrule.grid import nets
from ferrule.grid.page import package
from ferrule.style import Style

Known = tuple[str, str]
"""A fault as its kind and its text."""

_TWICE = "issue #296: two rows bring the one wire into a terminal, and each draws its end"
_BANK = "issue #245: a feed draws a symbol of the bank"
_EVERY = frozenset({"us", "iec", "iec-level"})

BANK_FAULTS: dict[str, tuple[str, frozenset[str], Known]] = {
    "bank, two rows that name one terminal after the rail": (
        _TWICE,
        _EVERY,
        ("twice", "TB:2, the end of P>TB:2 drawn 2 times"),
    ),
    "bank, a terminal with a feed of its own on another sheet": (
        _BANK,
        _EVERY,
        ("unplaced", "TB:A"),
    ),
}
"""The drawings of `tests/bank_shapes.py` with a known fault: its issue, the styles of `ways.STYLES` that show it, and the fault."""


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
