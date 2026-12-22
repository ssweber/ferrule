"""Known terminal and port faults of the drawings, with the issues that cover them.

Named drawings assert the exact faults in each style. The random bank
drawings count faults in batches. A fix fails the old expectation.
"""

from __future__ import annotations

from collections.abc import Sequence

from ferrule.built import BuiltProject, BuiltSheet, odd_returns, row_refs
from ferrule.grid import nets
from ferrule.grid.cells import Grid
from ferrule.grid.page import package
from ferrule.ids import PinId
from ferrule.style import Style

Known = tuple[str, str]
"""A fault as its kind and its text."""


def twice(number: int) -> Known:
    return "twice", f"TB:{number} drawn 2 times"


# All three styles show the same faults. A bridge can draw the terminal again even
# when only one row names it (#304 step 5).
BANK_FAULTS: dict[str, tuple[str, list[Known]]] = {
    "bank, a terminal with a feed of its own on another sheet": ("#245", [("unplaced", "TB:A")]),
    "bank, three rows of one sheet": ("#300", [twice(2)]),
    "bank, an Or with a terminal in one branch, on a later sheet": ("#300", [twice(2)]),
    "bank, a branch behind a switch, below a block from the bank": (
        "#300 and #304",
        [twice(1), twice(2)],
    ),
    "bank, a comb on one sheet": ("#304", [twice(5)]),
    "4 terminals, an Or over a row, the feed above": ("#300", [twice(6)]),
}

# The random banks repeat those cases. Each key is the first seed of a batch of 50. Its values
# count the "twice" faults (#300, #304), the "unlisted" faults (#245, #298), the "unplaced"
# faults (#245) and the "barless" faults (#298). The last value is a hash of the seed and the
# text of each fault, so that a new fault can't take the place of a fixed one.
#
# A "barless" line runs from one terminal of a bar to another, past terminals that the
# sheet does not draw. A reader takes it for one jumper between the two. How the page should show
# the terminals between them is question (b) of #304.
BANK_COUNTS = {
    0: (61, 22, 21, 4, "9d098fd0"),
    50: (51, 11, 18, 8, "ee5c891e"),
    100: (75, 16, 10, 7, "8f0e0c22"),
    150: (56, 15, 11, 7, "f9383f27"),
    200: (53, 19, 22, 4, "505ef38f"),
    250: (53, 27, 22, 6, "9b5ead7a"),
    300: (79, 15, 10, 8, "fc4a7055"),
    350: (73, 12, 19, 8, "794bac63"),
    400: (74, 19, 21, 10, "66424633"),
    450: (70, 26, 16, 6, "2652cf78"),
    500: (56, 17, 13, 6, "59535186"),
    550: (78, 16, 11, 8, "b7f5bc26"),
    600: (48, 23, 15, 13, "a59110f4"),
    650: (73, 20, 20, 11, "25d8cfac"),
    700: (84, 24, 13, 12, "6c60cf73"),
    750: (66, 13, 12, 9, "b6dd8ab4"),
    800: (80, 18, 21, 11, "27ac32ac"),
    850: (60, 21, 15, 8, "631d9827"),
    900: (81, 22, 24, 7, "69afc744"),
    950: (70, 27, 23, 9, "7523680a"),
}


def relay(n: int) -> Known:
    return "unlisted", f"P>R{n}:A1 at R{n}:A1"


# Issue #304, steps 4 and 7. Two rows enter one terminal, or two cells of a relay
# both claim its one incoming wire.
PROBE_FAULTS = {
    "return on a terminal": [twice(2)],
    "screws, a loop of returns through a bank": [twice(2)],
    "screws, a loop of ret= through a bank": [twice(2)],
    "screws, a loop of contacts through a terminal": [twice(1)],
    "screws, a loop through two terminals": [twice(1)],
    "screws, a bank fed from both minus screws of a supply": [twice(2)],
    "screws, returns that name each other, and one that names a rail": [relay(1)],
    "screws, a ret= and a .pin() in one loop": [relay(1)],
    "screws, two rings of ret=, and one starts from the other": [relay(1), relay(3), relay(4)],
    "screws, two ret=, one on a joined screw": [relay(2)],
}


# Issue #304 step 7. The cut tests repeat one PLC input, or cycle through seven switches
# thirty times. Only the first port of each pin lists the wire.
REPEATED_INPUT = [("unlisted", "TB:1>PLC1:X1 at PLC1:X1")]
REPEATED_CONTACT = [("unlisted", "P>LS1:13 at LS1:13")]
REPEATED_SWITCHES = [("unlisted", f"P>LS{n % 7 + 2}:13 at LS{n % 7 + 2}:13") for n in range(7, 30)]


def sensor_faults(built: BuiltProject, sheet: BuiltSheet) -> list[Known]:
    """#304 step 7. Only the first sensor port on a shared feed lists its wire.

    The two outputs of PX4 share one BN pin. The sensors of a field box
    share the wire to the home run, each at its own BN pin.
    """
    if not any(d.tag.startswith("PX") for d in built.devices):
        return []
    inputs = [
        line[0]
        for ref, _ in row_refs(sheet, odd_returns(built))
        for line in ref.pins
        if line and isinstance(line[0].pin, PinId) and line[0].pin.pin == "BN"
    ]
    seen = set()
    out: list[Known] = []
    for first in inputs:
        if first.wire is not None and first.wire in seen:
            out.append(("unlisted", f"{first.wire} at {first.pin}"))
        seen.add(first.wire)
    return out


def assert_faults(found: Sequence[object], expected: list[Known]) -> None:
    """Keep every other failure, including those of the checks outside nets."""
    assert [(f.kind, f.text) if isinstance(f, nets.Fault) else f for f in found] == expected


def assert_pages(
    pages: Sequence[Grid], built: BuiltProject, sheet: BuiltSheet, known: Sequence[Known] = ()
) -> None:
    """Check the whole sheet or the cut pages against the same expected faults."""
    assert_faults(nets.check_pages(pages, built, sheet), [*sensor_faults(built, sheet), *known])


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
