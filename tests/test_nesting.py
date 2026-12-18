"""A nested `power()` that starts from nothing in the blocks around it: the `not-tapped` warning."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import caret_text
from test_ret import LS1, R1, R2, R3, panel
from test_strips import build_any

from ferrule.built import BuiltProject
from ferrule.findings import Finding

STRIPS = (
    'TB = Strip("TB", [Bank("P", 4), Comb(), Bank("Q", 4)])\n'
    'TC = Strip("TC", [Bank("P", 4), Terminals(2)])'
)
PWS1 = (
    'PE = Rail("PE", earth=True)\n'
    'PWS1 = PowerSupply("PWS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)'
)
T1 = 'T1 = Transformer("T1", primary="480vac", secondary="115vac").spare("X1", "X2")'
CB1 = 'CB1 = Breaker("CB1", poles=2)'
MTR1 = 'PE = Rail("PE", earth=True)\nMTR1 = Motor("MTR1").pin(Earth, PE)'
DEVICES = "\n".join((STRIPS, CB1, MTR1, R1, R2, R3, LS1, 'FU1 = Fuse("FU1")', T1))
FED = "with power(P): feed(TB.P)\nwith power(N2): feed(TC.P)\n"


def drawing(rows: str) -> str:
    """Return a drawing whose banks TB.P and TC.P are on the rails P and N2, with *rows* on its sheet."""
    return panel(DEVICES, FED + rows)


def apart(built: BuiltProject) -> list[Finding]:
    """Return the `not-tapped` findings of *built*."""
    return [f for f in built.findings if f.code == "not-tapped"]


TAPS = {
    "a line of the block": "with power(P, ret=N1):\n    with power(P): load(R1)",
    "some of its lines": ("with power(P, N2):\n    load(T1)\n    with power(N2, ret=N1): load(R2)"),
    "its bank": "with power(TB.P, ret=N1):\n    with power(TB.P): load(R1)",
    "a bank that a comb joins to its bank": (
        "with power(TB.P, ret=N1):\n    with power(TB.Q): load(R1)"
    ),
    "the rail that feeds its bank": "with power(TB.P, ret=N1):\n    with power(P): load(R1)",
    "its return": "with power(P, ret=N1):\n    with power(N1): load(R1)\n    load(R2)",
    "its return, which no load uses": "with power(P, ret=N1):\n    with power(N1, ret=P): load(R1)",
    "a terminal in its ret=, which no load uses": (
        "with power(P, ret=TB.P):\n    with power(TB.P, ret=N1): load(R1)"
    ),
    "a terminal of another circuit in its ret=, which no load uses": (
        "with power(P, ret=TC.P):\n    with power(TC.P, ret=N1): load(R1)"
    ),
    "a name from a row": (
        "with power(P, ret=N1):\n    with wire(LS1) as A: ...\n    with power(A): load(R1)"
    ),
    "the end of the row around it": (
        "with power(P, ret=N1):\n"
        "    with wire(LS1) as A:\n        load(R2)\n        with power(A): load(R1)"
    ),
    "a name that is a branch of a row's Or": (
        "with power(P, ret=N1):\n    with wire(LS1) as A: load(R1)\n"
        "with power(P, ret=N1):\n"
        "    with wire(Or(A, R1.contact)): load(R2)\n    with power(A): load(R3)"
    ),
    "a screw of a part in a row": (
        "with power(P, ret=N1):\n    with wire(LS1):\n"
        '        load(R1)\n        with power(R1["A1"]): load(R2)'
    ),
    "the far side of a fuse": "with power(P, ret=N1):\n    feed(FU1)\n    with power(FU1): load(R1)",
    "a terminal that a row feeds": (
        "with power(P, ret=N1):\n    with wire(LS1): feed(TC[5])\n    with power(TC[5]): load(R1)"
    ),
    "what a nested block carries": (
        "with power(P, ret=N1):\n"
        "    with power(P):\n        with wire(LS1) as A: load(R2)\n    with power(A): load(R1)"
    ),
    "the outer of two blocks": (
        "with power(P, ret=N1):\n    with wire(LS1) as A:\n"
        "        with power(A):\n            with power(P): load(R1)\n        load(R2)"
    ),
}
# Each drawing uses only some of the devices, and a load on the return has one supply.
OTHER = {"device-unused", "unconnected-pin", "spare-connected", "same-supply"}


@pytest.mark.parametrize("rows", TAPS.values(), ids=TAPS)
def test_a_nested_block_that_taps_the_block_around_it_has_no_finding(
    tmp_path: Path, rows: str
) -> None:
    _, built = build_any(tmp_path, drawing(rows))
    assert {f.code for f in built.errors} <= OTHER, [str(f) for f in built.errors]
    assert apart(built) == []


def test_a_nested_block_taps_the_output_of_a_supply_that_a_row_feeds(tmp_path: Path) -> None:
    rows = (
        "with power(P, ret=N1):\n    load(PWS1)\n    with power(PWS1.pos, ret=PWS1.neg): load(R1)"
    )
    _, built = build_any(tmp_path, panel(f"{PWS1}\n{R1}", rows))
    assert [f.code for f in built.findings] == []
    # With the supply in a block of its own, the supply's output is no part of the block.
    rows = (
        "with power(P, ret=N1):\n    load(R2)\n"
        "    with power(PWS1.pos, ret=PWS1.neg): load(R1)\nwith power(P, ret=N1): load(PWS1)"
    )
    _, built = build_any(tmp_path, panel(f"{PWS1}\n{R1}\n{R2}", rows))
    (found,) = apart(built)
    assert found.hint.endswith("with power(PWS1.pos, ret=PWS1.neg): ...")


OWN = "give it a block of its own at the sheet's level"
NOTE = ". The block around it has ret=N1, so write that ret= too"
# The rows of each drawing, the label and the end of the hint.
APART = {
    "another bank": (
        "with power(TB.P, ret=N1):\n    with power(TC.P):\n        load(R1)",
        "TC.P starts a circuit that the block around it doesn't feed",
        f"{NOTE}: with power(TC.P, ret=N1): ...",
    ),
    "with a ret= of its own": (
        "with power(P, ret=N1):\n    with power(TC.P, ret=P): load(R1)",
        "TC.P starts a circuit that the block around it doesn't feed",
        ": with power(TC.P, ret=P): ...",
    ),
    "in a row": (
        "with power(P, ret=N1):\n    with wire(LS1):\n        load(R2)\n"
        "        with power(N2): load(R1)",
        "N2 starts a circuit that the block around it doesn't feed",
        f"{NOTE}: with power(N2, ret=N1): ...",
    ),
    "two lines": (
        "with power(N1):\n    with wire(LS1): load(R1)\n    with power(P, N2): load(T1)",
        "P and N2 start a circuit that the block around it doesn't feed",
        ": with power(P, N2): ...",
    ),
    "one of two lines": (
        "with power(P):\n    with wire(LS1): load(R1)\n    with power(P, N2): load(T1)",
        "N2 starts a circuit that the block around it doesn't feed",
        ": with power(P, N2): ...",
    ),
    "one line of a breaker of two poles, and one line of the block": (
        "with power(P, N1): feed(CB1)\n"
        "with power(N2):\n    with wire(LS1): load(R1)\n    with power(CB1, N2): load(MTR1)",
        "CB1 starts a circuit that the block around it doesn't feed",
        ": with power(CB1, N2): ...",
    ),
    "one of two places in parentheses": (
        "with power(TB.P):\n    with wire(LS1): load(R1)\n    with power((TB.Q, TC.P)): load(T1)",
        "TC.P starts a circuit that the block around it doesn't feed",
        ": with power((TB.Q, TC.P)): ...",
    ),
    "a name from another block": (
        "with power(N2, ret=N1):\n    with wire(LS1) as A: load(R2)\n"
        "with power(P, ret=N1):\n    with power(A): load(R1)",
        "A starts a circuit that the block around it doesn't feed",
        f"{NOTE}: with power(A, ret=N1): ...",
    ),
    "a block whose own nested block taps it": (
        "with power(P, ret=N1):\n    load(R2)\n    with power(N2):\n"
        "        with wire(LS1) as A: ...\n        with power(A): load(R1)",
        "N2 starts a circuit that the block around it doesn't feed",
        f"{NOTE}: with power(N2, ret=N1): ...",
    ),
}


@pytest.mark.parametrize(("rows", "label", "fix"), APART.values(), ids=APART)
def test_a_nested_block_that_taps_nothing_is_a_warning(
    tmp_path: Path, rows: str, label: str, fix: str
) -> None:
    _, built = build_any(tmp_path, drawing(rows))
    (found,) = apart(built)
    assert (found.level, found.message, found.hint) == ("warning", label, OWN + fix)
    assert caret_text(found).startswith("power(")


def test_a_block_taps_the_outermost_block_through_a_block_that_taps_nothing(tmp_path: Path) -> None:
    rows = (
        "with power(P, ret=N1):\n    with power(TC.P):\n        load(R1)\n"
        "        with power(P):\n            with wire(LS1): feed(TC[5])\n"
        "    with power(TC[5]): load(R3)"
    )
    (found,) = apart(build_any(tmp_path, drawing(rows))[1])
    assert found.message.startswith("TC.P starts")


# One mistake in the block around it, which another finding covers.
UNFED = {
    "a bank": ("TB.P", "load(R1)", "not-fed"),
    "a terminal": ("TC[5]", "load(R1)", "not-fed"),
    "a core of a cable": ("CBL3.BU", "load(R1)", "not-fed"),
    "a screw of a device": ('R3["A1"]', "load(R1)", "not-fed"),
    "a fuse": ("FU1", "load(R1)", "not-fed"),
    "one of two lines": ("TB.P, N2", "load(T1)", "not-fed"),
    "a ret= that a load uses": ("N2, ret=TB.P", "load(R1)", "not-fed"),
    "a part in a row": ("N2", "with wire(LS1.coyl): load(R1)", "unknown-part"),
    "a part that ends a row in a row": ("N2", "with wire(LS1): load(R1.coyl)", "unknown-part"),
}


@pytest.mark.parametrize(("start", "row", "code"), UNFED.values(), ids=UNFED)
def test_a_block_around_it_with_a_finding_of_its_own_gives_no_second_one(
    tmp_path: Path, start: str, row: str, code: str
) -> None:
    devices = DEVICES + '\nCBL3 = Cable("CBL3", cores=["BN", "BU"])'
    rows = f"with power({start}):\n    {row}\n    with power(P): load(R2)"
    _, built = build_any(tmp_path, panel(devices, rows))
    assert code in {f.code for f in built.findings}
    assert apart(built) == []


def test_blocks_from_one_unrelated_bank_do_not_tap_each_other(tmp_path: Path) -> None:
    rows = "with power(P, ret=N1):\n    with power(TC.P): load(R1)\n    with power(TC.P): load(R2)"
    _, built = build_any(tmp_path, drawing(rows))
    assert len(apart(built)) == 2


def test_the_hint_keeps_the_return_of_the_rows(tmp_path: Path) -> None:
    nested = "with power(TB.P, ret=N1):\n    load(R2)\n    with power(TC.P): load(R1)"
    moved = "with power(TB.P, ret=N1):\n    load(R2)\nwith power(TC.P, ret=N1): load(R1)"
    _, before = build_any(tmp_path, drawing(nested))
    _, after = build_any(tmp_path, drawing(moved))
    assert len(apart(before)) == 1
    assert apart(after) == []
    assert {(w.start, w.end) for w in before.wires} == {(w.start, w.end) for w in after.wires}


def test_a_nested_block_taps_a_terminal_that_a_later_row_feeds(tmp_path: Path) -> None:
    # The order of the rows never changes which findings the build reports (decisions #201).
    rows = (
        "with power(P, ret=N1):\n    with power(TC[5]): load(R1)\n    with wire(LS1): feed(TC[5])"
    )
    assert apart(build_any(tmp_path, drawing(rows))[1]) == []


@pytest.mark.parametrize(
    ("rows", "code"),
    [
        # A row of this block that feeds the part would mend both.
        ("with power(P, ret=N1):\n    load(R2)\n    with power(TC[5]): load(R1)", "not-fed"),
        ("with power(P, ret=N1):\n    load(R2)\n    with power(FU1): load(R1)", "not-fed"),
        ('with power(P, ret=N1):\n    load(R2)\n    with power(FU1["2"]): load(R1)', "not-fed"),
        # The build can't tell what a row with a mistake carries.
        (
            "with power(P, ret=N1):\n    with wire(LS1.coyl) as A: ...\n    with power(A): load(R1)",
            "unknown-part",
        ),
    ],
)
def test_a_start_with_a_finding_of_its_own_gets_no_second_one(
    tmp_path: Path, rows: str, code: str
) -> None:
    _, built = build_any(tmp_path, drawing(rows))
    assert code in {f.code for f in built.findings}
    assert apart(built) == []


# tests/test_resolve.py builds each of these with its rows in other orders.
ORDER_CASES = {
    **{f"nested, taps {name}": drawing(rows) for name, rows in TAPS.items()},
    **{f"nested, {name}": drawing(rows) for name, (rows, _, _) in APART.items()},
}
