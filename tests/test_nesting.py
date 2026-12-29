"""A nested `power()` that starts from nothing in the blocks around it: the `not-tapped` warning."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_build import caret_text
from test_ret import LS1, R1, R2, R3, panel
from test_strips import build_any
from texts import without_apart, without_ratings

from ferrule.built import BuiltProject
from ferrule.findings import Finding

STRIPS = (
    'TB = Strip("TB", P=Bank(4), J=Comb(), Q=Bank(4))\nTC = Strip("TC", P=Bank(4), T=Terminals(2))'
)
PWS1 = 'PE = Rail.earth("PE")\nPWS1 = PowerSupply("PWS1", volts_out="24vdc").pin(Earth, PE)'
T1 = 'T1 = Transformer("T1", primary="480vac", secondary="115vac").spare("X1", "X2")'
DEVICES = {
    "R1": R1,
    "R2": R2,
    "R3": R3,
    "LS1": LS1,
    "LS2": 'LS2 = LimitSwitch("LS2")',
    "LS3": 'LS3 = LimitSwitch("LS3")',
    "PWS1": PWS1,
    "FU1": 'FU1 = Fuse("FU1")',
    "CB1": 'CB1 = Breaker("CB1", poles=2)',
    "MTR1": 'PE = Rail.earth("PE")\nMTR1 = Motor("MTR1").pin(Earth, PE)',
    "T1": T1,
}
CABLE = 'CBL3 = Cable("CBL3", cores=["BN", "BU"], ends=(MAIN, Location("Field")))\n'
FED = "with power(P): feed(TB.P)\nwith power(N2): feed(TC.P)\n"


def sheet(rows: str, after: str = "") -> str:
    """Return a drawing with *rows* on its sheet, then *after*, and the devices that they name."""
    devices = [text for tag, text in DEVICES.items() if re.search(rf"\b{tag}\b", rows + after)]
    text = panel("\n".join((STRIPS, *devices)), rows, after)
    return text.replace("with Sheet", CABLE + "with Sheet", 1) if "CBL3" in rows else text


def drawing(rows: str) -> str:
    """Return a drawing with *rows* after the rows that put TB.P on the rail P and TC.P on N2."""
    return sheet(FED + rows)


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
    "its return": "with power(P, ret=N1):\n    with power(N1, ret=P): load(R1)\n    load(R2)",
    "its return, which no load uses": "with power(P, ret=N1):\n    with power(N1, ret=P): load(R1)",
    "a terminal in its ret=, which no load uses": (
        "with power(P, ret=TB.P):\n    with power(TB.P, ret=N1): load(R1)"
    ),
    "a terminal of another circuit in its ret=, which no load uses": (
        "with power(P, ret=TC.P):\n    with power(TC.P, ret=N1): load(R1)"
    ),
    "a name from a row": (
        "with power(P, ret=N1):\n    with wire(LS1.no) as A: ...\n    with power(A): load(R1)"
    ),
    "the end of the row around it": (
        "with power(P, ret=N1):\n"
        "    with wire(LS1.no) as A:\n        load(R2)\n        with power(A): load(R1)"
    ),
    "a name that is a branch of a row's Or": (
        "with power(P, ret=N1):\n    with wire(LS1.no) as A: load(R1)\n"
        "with power(P, ret=N1):\n"
        "    with wire(Or(A, LS2.no)): load(R2)\n    with power(A): load(R3)"
    ),
    "a screw of a part in a row": (
        "with power(P, ret=N1):\n    with wire(LS1.no):\n"
        '        load(R1)\n        with power(R1["A1"]): load(R2)'
    ),
    "the far side of a fuse": "with power(P, ret=N1):\n    feed(FU1)\n    with power(FU1): load(R1)",
    "a terminal that a row feeds": (
        "with power(P, ret=N1):\n    with wire(LS1.no): feed(TC[5])\n    with power(TC[5]): load(R1)"
    ),
    "what a nested block carries": (
        "with power(P, ret=N1):\n"
        "    with power(P):\n        with wire(LS1.no) as A: load(R2)\n    with power(A): load(R1)"
    ),
    "the outer of two blocks": (
        "with power(P, ret=N1):\n    with wire(LS1.no) as A:\n"
        "        with power(A):\n            with power(P): load(R1)\n        load(R2)"
    ),
}


@pytest.mark.parametrize("rows", TAPS.values(), ids=TAPS)
def test_a_nested_block_that_taps_the_block_around_it_has_no_finding(
    tmp_path: Path, rows: str
) -> None:
    _, built = build_any(tmp_path, drawing(rows))
    assert built.errors == []
    assert apart(built) == []


def test_a_nested_block_taps_the_output_of_a_supply_that_a_row_feeds(tmp_path: Path) -> None:
    rows = (
        "with power(P, ret=N1):\n    load(PWS1)\n    with power(PWS1.pos, ret=PWS1.neg): load(R1)"
    )
    _, built = build_any(tmp_path, sheet(rows))
    assert [f.code for f in without_ratings(built.findings)] == []
    # With the supply in a block of its own, the supply's output is no part of the block.
    rows = (
        "with power(P, ret=N1):\n    load(R2)\n"
        "    with power(PWS1.pos, ret=PWS1.neg): load(R1)\nwith power(P, ret=N1): load(PWS1)"
    )
    _, built = build_any(tmp_path, sheet(rows))
    (found,) = apart(built)
    assert found.hint.endswith("with power(PWS1.pos, ret=PWS1.neg): ...")


def test_a_point_with_no_wire_comes_after_every_point_that_has_one(tmp_path: Path) -> None:
    # A `ret=` adds a wire and no connection. So N2's first wire has a higher index than the
    # number of connections, and N2 still comes before a point with no wire.
    rows = (
        "with power(P, ret=N1):\n    load(PWS1)\n    with power(PWS1.pos, ret=PWS1.neg): load(R1)\n"
        "with power(P, ret=N2): load(R2)"
    )
    _, built = build_any(tmp_path, sheet(rows))
    wired = [any(w.point == p.id for w in built.wires) for p in built.points]
    assert False in wired and True in wired
    assert wired == sorted(wired, reverse=True)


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
        "with power(P, ret=N1):\n    with wire(LS1.no):\n        load(R2)\n"
        "        with power(N2): load(R1)",
        "N2 starts a circuit that the block around it doesn't feed",
        f"{NOTE}: with power(N2, ret=N1): ...",
    ),
    "two lines": (
        "with power(N1):\n    with wire(LS1.no): feed(TC[5])\n    with power(P, N2): load(T1)",
        "P and N2 start a circuit that the block around it doesn't feed",
        ": with power(P, N2): ...",
    ),
    "one of two lines": (
        "with power(P):\n    with wire(LS1.no): feed(TC[5])\n    with power(P, N2): load(T1)",
        "N2 starts a circuit that the block around it doesn't feed",
        ": with power(P, N2): ...",
    ),
    "one line of a breaker of two poles, and one line of the block": (
        "with power(P, N1): feed(CB1)\n"
        "with power(N2):\n    with wire(LS1.no): feed(TC[5])\n    with power(CB1, N2): load(MTR1)",
        "CB1 starts a circuit that the block around it doesn't feed",
        ": with power(CB1, N2): ...",
    ),
    "one of two places in parentheses": (
        "with power(TB.P):\n    with wire(LS1.no): feed(TC[5])\n    with power((TB.Q, TC.P)): load(T1)",
        "TC.P starts a circuit that the block around it doesn't feed",
        ": with power((TB.Q, TC.P)): ...",
    ),
    "a name from another block": (
        "with power(N2, ret=N1):\n    with wire(LS1.no) as A: load(R2)\n"
        "with power(P, ret=N1):\n    with power(A): load(R1)",
        "A starts a circuit that the block around it doesn't feed",
        f"{NOTE}: with power(A, ret=N1): ...",
    ),
    "a block whose own nested block taps it": (
        "with power(P, ret=N1):\n    load(R2)\n    with power(N2):\n"
        "        with wire(LS1.no) as A: ...\n        with power(A): load(R1)",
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
        "        with power(P):\n            with wire(LS1.no): feed(TC[5])\n"
        "    with power(TC[5]): load(R3)"
    )
    (found,) = apart(build_any(tmp_path, drawing(rows))[1])
    assert found.message.startswith("TC.P starts")


FEED = "with power(P): feed(TB.P)\n"
IN = "\n    with power(P, ret=N1): load(R2)"
SUPPLIED = "\n    with power(PWS1.pos, ret=PWS1.neg): load(R2)"
NAMED = "with power(P, ret=N1):\n    with wire(LS1.no) as A: load(R1)\n"
# The rows of a sheet with one mistake, the codes of its errors, the rows with the mistake fixed,
# and whether the nested block is in the wrong place.
MISTAKES = {
    "a bank that nothing feeds": (
        "with power(TB.P, ret=N1):\n    load(R1)" + IN,
        {"not-fed"},
        FEED + "with power(TB.P, ret=N1):\n    load(R1)" + IN,
        False,
    ),
    "a terminal that nothing feeds": (
        "with power(TC[5], ret=N1):\n    load(R1)" + IN,
        {"not-fed"},
        "with power(N2): feed(TC[5])\nwith power(TC[5], ret=N1):\n    load(R1)" + IN,
        True,
    ),
    "a core that nothing feeds": (
        "with power(CBL3.BU, ret=N1):\n    load(R1)" + IN,
        {"not-fed"},
        "with power(P): feed(CBL3.BU)\nwith power(CBL3.BU, ret=N1):\n    load(R1)" + IN,
        False,
    ),
    "a screw that nothing feeds": (
        'with power(R3["A1"], ret=N1):\n    load(R1)' + IN,
        {"not-fed", "unconnected-pin"},
        'with power(P, ret=N1): load(R3)\nwith power(R3["A1"], ret=N1):\n    load(R1)' + IN,
        False,
    ),
    "a fuse that nothing feeds": (
        "with power(FU1, ret=N1):\n    load(R1)" + IN,
        {"not-fed"},
        "with power(P): feed(FU1)\nwith power(FU1, ret=N1):\n    load(R1)" + IN,
        True,
    ),
    "one of two lines that nothing feeds": (
        "with power(TB.P, N2):\n    load(T1)" + IN,
        {"not-fed"},
        FEED + "with power(TB.P, N2):\n    load(T1)" + IN,
        False,
    ),
    "a ret= that nothing feeds": (
        "with power(N2, ret=TB.P):\n    load(R1)" + IN,
        {"not-fed"},
        FEED + "with power(N2, ret=TB.P):\n    load(R1)" + IN,
        False,
    ),
    "a nested start that nothing feeds": (
        "with power(P, ret=N1):\n    load(R2)\n    with power(TC[5]): load(R1)",
        {"not-fed"},
        "with power(N2): feed(TC[5])\n"
        "with power(P, ret=N1):\n    load(R2)\n    with power(TC[5]): load(R1)",
        True,
    ),
    "a nested fuse that nothing feeds": (
        "with power(P, ret=N1):\n    load(R2)\n    with power(FU1): load(R1)",
        {"not-fed"},
        "with power(P, ret=N1):\n    load(R2)\n    feed(FU1)\n    with power(FU1): load(R1)",
        False,
    ),
    "an unknown part in a header": (
        "with power(N2, ret=N1):\n    with wire(LS1.coyl): load(R1)" + IN,
        {"unknown-part"},
        "with power(N2, ret=N1):\n    with wire(LS1.no): load(R1)" + IN,
        True,
    ),
    "an unknown part that a name comes from": (
        "with power(P, ret=N1):\n    with wire(LS1.coyl) as A: ...\n    with power(A): load(R1)",
        {"unknown-part"},
        "with power(P, ret=N1):\n    with wire(LS1.no) as A: ...\n    with power(A): load(R1)",
        False,
    ),
    "an unknown part at the end of a row": (
        "with power(N2, ret=N1):\n    with wire(LS1.no): load(R1.coyl)" + IN,
        {"unknown-part"},
        "with power(N2, ret=N1):\n    with wire(LS1.no): load(R1)" + IN,
        True,
    ),
    "two items in a load": (
        "with power(P, ret=N1):\n    load(PWS1, R1)" + SUPPLIED,
        {"endpoint-count"},
        "with power(P, ret=N1):\n    load(PWS1)\n    load(R1)" + SUPPLIED,
        False,
    ),
    "two items in parentheses in a load": (
        "with power(P, ret=N1):\n    load((PWS1, R1))" + SUPPLIED,
        {"endpoint-count"},
        "with power(P, ret=N1):\n    load(PWS1)\n    load(R1)" + SUPPLIED,
        False,
    ),
    "a list in a load": (
        "with power(P, ret=N1):\n    load([PWS1])" + SUPPLIED,
        {"bad-item", "unconnected-pin"},
        "with power(P, ret=N1):\n    load(PWS1)" + SUPPLIED,
        False,
    ),
    "a point in a header": (
        NAMED + "with power(P, ret=N1):\n    with wire(LS2.no, A): load(R3)\n"
        "    with power(A): load(R2)",
        {"point-in-header"},
        NAMED + "with power(P, ret=N1):\n    with wire(Or(A, LS2.no)): load(R3)\n"
        "    with power(A): load(R2)",
        False,
    ),
    "a rail in a header": (
        "with power(P, ret=N1):\n    with wire(LS1.no, N2): load(R1)\n    with power(N2): load(R2)",
        {"point-in-header"},
        "with power(P, ret=N1):\n    with wire(LS1.no): load(R1)\n    with power(N2): load(R2)",
        True,
    ),
    "a point between the contacts of an And": (
        NAMED + "with power(P, ret=N1):\n    with wire(And(LS2.no, A, LS3.no)): load(R3)\n"
        "    with power(A): load(R2)",
        {"point-in-header"},
        NAMED + "with power(P, ret=N1):\n    with wire(Or(LS2.no, And(A, LS3.no))): load(R3)\n"
        "    with power(A): load(R2)",
        False,
    ),
    "a ret= that is not a point": (
        "with power(P, ret=(N1,)):\n    with power(N1, ret=P): load(R1)",
        {"bad-item"},
        "with power(P, ret=N1):\n    with power(N1, ret=P): load(R1)",
        False,
    ),
}


@pytest.mark.parametrize(("wrong", "codes", "right", "warns"), MISTAKES.values(), ids=MISTAKES)
def test_an_error_anywhere_in_the_build_keeps_the_advice_back(
    tmp_path: Path, wrong: str, codes: set[str], right: str, warns: bool
) -> None:
    _, built = build_any(tmp_path, sheet(wrong))
    assert {f.code for f in built.errors} == codes
    assert apart(built) == []
    _, built = build_any(tmp_path, sheet(right))
    assert built.errors == []
    assert len(apart(built)) == warns


@pytest.mark.parametrize("device", ["R1", "R3"])
def test_an_error_on_any_sheet_keeps_the_advice_back(tmp_path: Path, device: str) -> None:
    rows = "with power(P, ret=N1):\n    load(R1)\n    with power(N2): load(R2)"
    after = 'with Sheet("T"):\n    with power(P, ret=N1): load(R3)\n'
    _, built = build_any(tmp_path, sheet(rows, f'{after}{device}.pin("A9", P)\n'))
    assert [f.code for f in without_apart(built.findings)] == ["unknown-pin"]
    _, built = build_any(tmp_path, sheet(rows, after))
    assert [f.code for f in without_apart(built.findings)] == ["not-tapped"]


@pytest.mark.parametrize("ret", ["TB.P", "TC[6]", "PWS1.neg", 'R1["A2"]'])
def test_a_block_carries_a_ret_that_no_load_uses(tmp_path: Path, ret: str) -> None:
    fed = "with power(P): feed(TB.P)\nwith power(N1): feed(TC[6])\n"
    loads = "with power(P, ret=N1):\n    load(R1)\n    load(PWS1)\n"
    loads += "with power(PWS1.pos, ret=PWS1.neg): load(R3)\n"
    outer = f"with power(P, ret={ret}):\n    with wire(LS1.no): feed(TC[5])\n"
    _, built = build_any(tmp_path, sheet(f"{fed}{loads}{outer}    with power(N2, ret=P): load(R2)"))
    assert built.errors == []
    (found,) = apart(built)
    assert found.message.startswith("N2 starts")
    # A block from the point of the ret= taps the outer block, whatever name it writes.
    start = {"TB.P": "TB.Q", "TC[6]": "N1", 'R1["A2"]': "N1"}.get(ret, ret)
    back = "P" if start != "TB.Q" else "N1"
    _, built = build_any(
        tmp_path, sheet(f"{fed}{loads}{outer}    with power({start}, ret={back}): load(R2)")
    )
    assert built.errors == []
    assert apart(built) == []


def test_a_warning_does_not_keep_the_advice_back(tmp_path: Path) -> None:
    rows = "with power(P, ret=N1):\n    load(R2)\n    feed(TC[5])\n    with power(N2): load(R1)"
    _, built = build_any(tmp_path, sheet(rows))
    assert [(f.code, f.level) for f in without_apart(built.findings)] == [
        ("not-started", "warning"),
        ("not-tapped", "warning"),
    ]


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
    # The order of the rows never changes which findings the build reports.
    rows = "with power(P, ret=N1):\n    with power(TC[5]): load(R1)\n    with wire(LS1.no): feed(TC[5])"
    assert apart(build_any(tmp_path, drawing(rows))[1]) == []


# tests/test_resolve.py builds each of these with its rows in other orders.
ORDER_CASES = {
    **{f"nested, taps {name}": drawing(rows) for name, rows in TAPS.items()},
    **{f"nested, {name}": drawing(rows) for name, (rows, _, _) in APART.items()},
}
