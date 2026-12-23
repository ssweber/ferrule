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
    # The wire that joins the two branches starts at TB:2, and the page draws only TB:1.
    "bank, a branch around two switches that is the terminal before the Or": (
        "#304",
        [("strayed", "TB:2>LS2:14"), ("undrawn", "TB:2, the end of TB:2>LS2:14")],
    ),
    # The build joins the two branches by a wire between TB:6 and TB:1, and the page draws neither.
    "bank, a comb whose banks end the two branches of an Or": (
        "#304",
        [
            ("barless", "the line from TB:2 to TB:7"),
            ("undrawn", "TB:1, the end of TB:6>TB:1"),
            ("undrawn", "TB:6, the end of TB:6>TB:1"),
        ],
    ),
    # In these, no wire ends at one of the terminals that the line passes, so the build has no bar
    # there.
    "bank, a last branch that is the terminal at the head of the block": (
        "#304 question (b)",
        [("barless", "the line from TB:1 to TB:2")],
    ),
    "bank, a feed, and an Or of the bank after another terminal": (
        "#304 question (b)",
        [("barless", "the line from TB:1 to TB:3")],
    ),
    "bank, a feed, and a body of the bank after another terminal": (
        "#304 question (b)",
        [("barless", "the line from TB:1 to TB:3")],
    ),
    # On sheet B the line passes TB:2, which only sheet A draws.
    "bank, an Or after two banks, with an Or in its second branch": (
        "#304 question (b)",
        [("barless", "the line from TB:1 to TB:3")],
    ),
    # Two rows each bring a wire of their own to TB:2.
    "bank, a feed and a row under a switch, of a terminal that a switched row draws": (
        "#304 question (c)",
        [twice(2)],
    ),
    # One row brings TB:1 the wire from P, and the other row the wire from TB:5.
    "bank, a row from a terminal of no bank back to the bank that feeds it": (
        "#304 question (c)",
        [twice(1)],
    ),
    # The row of sheet B that names TB:5 stands for the wire that sheet A brings to TB:2.
    "bank, a comb with rows and a branch that enter both banks": (
        "#304",
        [
            ("unlisted", "TB:12>TB:2 at TB:5"),
            ("undrawn", "TB:12, the end of TB:12>TB:2"),
        ],
    ),
}

# The random banks have faults of the same kinds. Each key is the first seed of a batch of 50. Its
# values count the "twice" faults and the "barless" faults (#298).
# The last value is a hash of the seed and the text of each fault, so that a fault can't take the
# place of a fixed one. A "twice" fault has one of two causes. A line along the bar draws the
# terminal again (#304 step 5), or two items each bring a wire of their own to it (question (c)
# of #304).
#
# A "barless" line runs from one terminal of a bar to another, past terminals that the
# sheet does not draw. A reader takes it for one jumper between the two. How the page should show
# the terminals between them is question (b) of #304.
BANK_COUNTS = {
    0: (1, 1, "208c4fd1"),
    50: (1, 2, "36a39fe8"),
    100: (1, 0, "713ca2b7"),
    150: (1, 0, "5b6d4dd9"),
    200: (2, 0, "cfddd3b6"),
    250: (1, 0, "cf8d24d5"),
    300: (1, 2, "f6a22c3a"),
    350: (3, 0, "c659e4c6"),
    400: (1, 1, "2ad459d5"),
    450: (0, 0, "e3b0c442"),
    500: (2, 0, "0fb0db31"),
    550: (1, 1, "cb4a3951"),
    600: (1, 1, "53466191"),
    650: (3, 1, "dc760c1d"),
    700: (1, 0, "6aaa080e"),
    750: (2, 0, "5e33c749"),
    800: (1, 0, "61f12685"),
    850: (2, 1, "7e6f3e65"),
    900: (0, 0, "e3b0c442"),
    950: (3, 0, "8c67db00"),
}

# The faults of `random_ahead()`, by the seed.
AHEAD_FAULTS: dict[int, list[Known]] = {
    # Two rows each bring a wire of their own to T3:1 (question (c) of #304).
    16: [("twice", "T3:1 drawn 2 times")],
    # The rows go on from T3:3 to T3:2, and the build has no bar between the two (question (b) of
    # #304).
    187: [("barless", "the line from T3:2 to T3:3")],
}

# The faults of `random_sheets()`, by the first seed of a batch of 50, with the count of each kind
# and a hash as in `BANK_COUNTS`. The "twice" faults have the two causes that `BANK_COUNTS` names,
# and the "barless" faults its one cause. Almost every "unlisted" fault comes from two rows that
# go through the same two terminals in opposite directions. The page then draws the wire between
# the two twice (question (c) of #304).
#
# In seed 911 the page of sheet B draws no line for the wire TB:5>TB:A, as in "a comb with rows
# and a branch that enter both banks" (#304).
SHEET_COUNTS: dict[int, tuple[dict[str, int], str]] = {
    0: ({"barless": 3, "twice": 31, "unlisted": 5}, "5932bdf4"),
    50: ({"barless": 2, "twice": 32, "unlisted": 13}, "a42d836c"),
    100: ({"barless": 1, "twice": 17, "unlisted": 2}, "f98a6cfc"),
    150: ({"barless": 2, "twice": 32, "unlisted": 8}, "984584ec"),
    200: ({"barless": 2, "twice": 14, "unlisted": 4}, "73fda658"),
    250: ({"twice": 26, "unlisted": 12}, "6ea437d5"),
    300: ({"twice": 41, "unlisted": 8}, "75b19471"),
    350: ({"barless": 1, "twice": 27, "unlisted": 8}, "b9582563"),
    400: ({"barless": 1, "twice": 11, "unlisted": 3}, "47efc483"),
    450: ({"barless": 1, "twice": 34, "unlisted": 14}, "7b9a2ea5"),
    500: ({"barless": 1, "twice": 22, "unlisted": 12}, "4ab377be"),
    550: ({"barless": 5, "twice": 24, "unlisted": 4}, "ceed73dd"),
    600: ({"barless": 2, "twice": 37, "unlisted": 10}, "989de642"),
    650: ({"barless": 1, "twice": 21, "unlisted": 6}, "746fec88"),
    700: ({"barless": 1, "twice": 12, "unlisted": 2}, "64b400b5"),
    750: ({"barless": 1, "twice": 38, "unlisted": 12}, "937b7447"),
    800: ({"twice": 12, "unlisted": 6}, "f6f0c6f0"),
    850: ({"barless": 5, "twice": 26, "unlisted": 6}, "9f1ea650"),
    900: ({"barless": 4, "twice": 23, "undrawn": 2, "unlisted": 8}, "80387f0a"),
    950: ({"twice": 29, "unlisted": 6}, "f4cdab65"),
}


def relay(n: int) -> Known:
    return "unlisted", f"P>R{n}:A1 at R{n}:A1"


# Issue #304 step 7. Two cells of a relay both claim its one incoming wire.
PROBE_FAULTS = {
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
