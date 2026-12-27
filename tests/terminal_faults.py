"""Known terminal and port faults of the drawings, with the issues that cover them.

Named drawings and random banks assert the exact faults. The random sheets
count faults in batches. A fix fails the old expectation.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from once import takes

from ferrule.built import BuiltProject, BuiltSheet, row_refs
from ferrule.grid import nets
from ferrule.grid.cells import Grid
from ferrule.grid.joined import rows_joined
from ferrule.grid.page import package
from ferrule.ids import PinId
from ferrule.style import Style

Known = tuple[str, str]
"""A fault as its kind and its text."""


def twice(number: int) -> Known:
    return "twice", f"TB:{number} drawn 2 times"


# All three styles show the same faults.
BANK_FAULTS: dict[str, tuple[str, list[Known]]] = {
    # The wire that joins the two branches starts at TB:2, and the page draws only TB:1.
    "bank, a branch around two switches that is the terminal before the Or": (
        "#424",
        [("strayed", "TB:2>LS2:14"), ("undrawn", "TB:2, the end of TB:2>LS2:14")],
    ),
    # The build joins the two branches by a wire between TB:6 and TB:1, and the page draws neither.
    "bank, a comb whose banks end the two branches of an Or": (
        "#424",
        [
            ("undrawn", "TB:1, the end of TB:6>TB:1"),
            ("undrawn", "TB:6, the end of TB:6>TB:1"),
        ],
    ),
    # The first row runs from TB:5 back to TB:1, and the second row from TB:1 to TB:5.
    "bank, a row from a terminal of no bank back to the bank that feeds it": (
        "#304 step 7",
        [("repeated", "TB:1>TB:5 into TB:5")],
    ),
    # The row of sheet B that names TB:5 stands for the wire that sheet A brings to TB:2.
    "bank, a comb with rows and a branch that enter both banks": (
        "#424",
        [("unlisted", "TB:12>TB:2 into TB:5")],
    ),
}

# The faults of `random_banks()`, by the seed. In each, the page draws a terminal for an item that
# brings no wire to it, beside the symbol of another row. The item is a branch of an `Or`, a row or a
# feed. It can share the symbol of the other row.
BANK_KNOWN: dict[int, list[Known]] = {
    207: [twice(1)],
    324: [twice(2)],
    390: [twice(3)],
    578: [twice(3)],
    638: [twice(1)],
    732: [twice(1)],
}

# The faults of `random_sheets()`, by the first seed of a batch of 50. Each value counts the faults of
# each kind. It ends with a hash of the seed and the text of each fault, so that a fault can't take
# the place of a fixed one. A "repeated" fault comes from two rows that go through the same two
# terminals in opposite directions. The page then draws the wire between the two twice. A "twice"
# fault is a symbol that draws the end of no wire, or it has the cause that `BANK_KNOWN` names.
SHEET_COUNTS: dict[int, tuple[dict[str, int], str]] = {
    0: ({"repeated": 23, "unlisted": 3}, "7f761048"),
    50: ({"repeated": 22, "unlisted": 6}, "236c8b13"),
    100: ({"repeated": 15, "twice": 1, "unlisted": 1}, "8d23d132"),
    150: ({"repeated": 16, "unlisted": 4}, "52588de4"),
    200: ({"repeated": 11, "twice": 1, "unlisted": 2}, "edec0f14"),
    250: ({"repeated": 13, "unlisted": 6}, "fdc9029b"),
    300: ({"repeated": 25, "unlisted": 4}, "13d3142d"),
    350: ({"repeated": 23, "unlisted": 4}, "eff6f248"),
    400: ({"repeated": 6, "twice": 1, "unlisted": 2}, "32d0da6f"),
    450: ({"repeated": 20, "unlisted": 7}, "1d4a0a78"),
    500: ({"repeated": 21, "unlisted": 6}, "11e12d12"),
    550: ({"repeated": 12, "unlisted": 2}, "65d00b65"),
    600: ({"repeated": 19, "twice": 1, "unlisted": 5}, "0e5d1761"),
    650: ({"repeated": 8, "twice": 1, "unlisted": 3}, "e6f84e7c"),
    700: ({"repeated": 6, "unlisted": 1}, "8f40cd33"),
    750: ({"repeated": 21, "unlisted": 6}, "9824b3f5"),
    800: ({"repeated": 9, "unlisted": 3}, "d9f88e8d"),
    850: ({"repeated": 8, "unlisted": 3}, "67a72646"),
    900: ({"repeated": 16, "unlisted": 5}, "f07a8f5d"),
    950: ({"repeated": 18, "twice": 2, "unlisted": 3}, "66df62a6"),
}


def repeats(built: BuiltProject, sheet: BuiltSheet) -> list[Known]:
    """Return a "repeated" fault for each time that a row of *sheet* names a pin with its wire again.

    ferrule draws such rows as the drawing file has them (issue #568). Two
    rows can end at one coil through one terminal, or name one contact, one
    input or one supply pin of a sensor. The page draws the shared pin of a
    block device once, such as the common of its outputs (`Takes.several`).
    It also draws an odd return once for all the loads that share its pin.
    """
    once = takes(built, sheet).several
    refs = [ref for ref, _ in row_refs(sheet, {})]
    named = [line[0] for ref in refs for line in ref.pins if line]
    ends = [
        (at.pin, at.wire)
        for at in named
        if isinstance(at.pin, PinId) and at.pin not in once and at.wire and at.wire.end == at.pin
    ]
    return [
        ("repeated", f"{wire} into {pin}")
        for n, (pin, wire) in enumerate(ends)
        if (pin, wire) in ends[:n]
    ]


def unexpected(
    pages: Sequence[Grid], built: BuiltProject, sheet: BuiltSheet
) -> list[nets.Fault | Known]:
    """Return each fault of *pages* that `repeats()` does not expect, and each that is missing."""
    drawn = built if any(page.apart for page in pages) else rows_joined(built, sheet.number)
    (rows,) = (each for each in drawn.sheets if each.number == sheet.number)
    known = Counter(repeats(drawn, rows))
    out: list[nets.Fault | Known] = []
    for fault in nets.check_pages(pages, built, sheet):
        if known[fault.kind, fault.text]:
            known[fault.kind, fault.text] -= 1
        else:
            out.append(fault)
    return [*out, *known.elements()]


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
