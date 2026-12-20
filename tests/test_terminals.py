"""Picking terminals: a bare strip in a row, a wire on a bank, and the picks in the lock.

test_resolve.py builds the texts in GOOD with their rows in other orders.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_all, build_text, caret_text, codes, found
from test_ret import LS1, R1, R2, R3, panel
from test_strips import LS2, R1N, R2N, build_any, wires

import ferrule
from ferrule.built import BuiltProject
from ferrule.cli import main
from ferrule.wirelist import wire_list

R3N = R3.replace(".spare", ".pin(Return, N1).spare")
DEVICES = f"{LS1}\n{LS2}\n{R1N}\n{R2N}\n{R3N}"
HEAD = "with power(P):\n"


def strip(items: str, rows: str, after: str = "") -> str:
    return panel(f'TB = Strip("TB", {items})\n{DEVICES}', rows, after)


def two(first: str, second: str, size: int = 4) -> str:
    """Return a drawing with two rows on separate terminals."""
    return strip(f"T=Terminals({size})", f"{HEAD}    {first}\n    {second}\n    load(R3)")


ONE = "with wire(LS1, TB): load(R1)"
TWO = "with wire(LS2, TB): load(R2)"
# R1 to R3 land on the bank P, and their returns on the bank N.
BANK = panel(
    'TB = Strip("TB", P=Bank(2), N=Bank(2))\n' + "\n".join([R1, R2, R3]),
    "with power(P): feed(TB.P)\nwith power(N1): feed(TB.N)\n"
    "with power(TB.P, ret=TB.N):\n    load(R1)\n    load(R2)\n    load(R3)",
)
# Two banks on one point. The second group says how they are joined.
SPILL = (
    "with power(P): feed(TB.A)\n{join}"
    "with power(TB.A):\n    load(R1)\n    load(R2)\n    with wire(LS1): load(R3)\n"
    "    with wire(LS2): load(R3)"
)
COMBED = strip("A=Bank(2), J=Comb(), B=Bank(2)", SPILL.format(join=""))
WIRED = strip("A=Bank(2), B=Bank(2)", SPILL.format(join="with power(TB.A): feed(TB.B)\n"))
SEPARATE = strip("A=Bank(2), B=Bank(2)", SPILL.format(join=""))
# The row goes through three strips, and then through a bank.
THROUGH = panel(
    f'TA, TB, TC = [Strip(t, T=Terminals(2), P=Bank(2)) for t in ("TA", "TB", "TC")]\n{LS1}\n{R1N}',
    "with power(P): feed(TB.P)\nwith power(TB.P):\n    with wire(LS1, TA, TB, TC): load(R1)",
)
GOOD = {
    "two rows": two(ONE, TWO),
    "branch before": two(
        "with wire(LS1):\n        with wire(TB): load(R1)\n        with wire(TB): load(R2)",
        "with wire(LS2): load(R2)",
    ),
    "meet after": two(ONE, "with wire(LS2, TB): load(R1)\n    load(R2)"),
    "named": two("with wire(LS1, TB) as X: ...", "with wire(LS2): load(R1)")
    + "    with power(X): load(R2)\n",
    "bank": BANK,
    "comb": COMBED,
    "joined by a wire": WIRED,
    "three strips": THROUGH,
}


def picks(built: BuiltProject) -> dict[str, int | str]:
    return {t.key: t.number for t in built.terminals}


def lock_of(tmp_path: Path, text: str) -> dict[str, int | str]:
    """Build *text*, write the lock, and return the picks."""
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.errors == []
    ferrule.write_lock(built)
    return picks(built)


def again(tmp_path: Path, text: str) -> BuiltProject:
    _, built = build_text(tmp_path, text, "panel.py")
    return built


# ── a bare strip ────────────────────────────────────────────────────────


@pytest.mark.parametrize("text", GOOD.values(), ids=GOOD)
def test_a_second_build_changes_nothing(tmp_path: Path, text: str) -> None:
    path, built = build_text(tmp_path, text, "panel.py")
    assert built.errors == []
    assert ferrule.write_lock(built)
    second = ferrule.build(ferrule.record(path))
    assert wires(second) == wires(built)
    assert {t.origin for t in second.terminals} == {"lock"}
    assert not ferrule.write_lock(second)
    assert [f.code for f in second.findings] == [f.code for f in built.findings]


def test_the_build_picks_left_to_right(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, GOOD["two rows"], "panel.py")
    assert built.findings == []
    assert {("LS1:14", "TB:1", "1"), ("TB:1", "R1:A1", "1"), ("LS2:14", "TB:2", "2")} <= wires(
        built
    )
    assert ("1", "LS1:14", "TB:1", "2", "panel.py:14") in wire_list(built)
    assert ferrule.new_terminals(built) == {"TB LS1:14 R1:A1": "1", "TB LS2:14 R2:A1": "2"}


def test_a_pick_is_never_a_bank_or_a_terminal_that_a_row_names(tmp_path: Path) -> None:
    text = strip(
        "P=Bank(2), T=Terminals(1), N=Bank(1), T2=Terminals(2)",
        f"{HEAD}    {ONE}\n    with wire(LS2, TB[3]): load(R2)\n    load(R3)",
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []
    assert picks(built) == {"TB LS1:14 R1:A1": 5}


@pytest.mark.parametrize("text", [GOOD["branch before"], GOOD["meet after"]])
def test_rows_with_a_pin_in_common_have_two_terminals(tmp_path: Path, text: str) -> None:
    assert sorted(lock_of(tmp_path, text).values()) == [1, 2]


def test_a_row_passes_through_several_strips(tmp_path: Path) -> None:
    assert lock_of(tmp_path, THROUGH) == {
        "TA LS1:14 TB": 1,
        "TB TA TC": 1,
        "TC TB R1:A1": 1,
        "TB:P P": 3,
        "TB:P LS1:13": 3,
    }


def test_rows_in_another_order_keep_their_terminals(tmp_path: Path) -> None:
    lock_of(tmp_path, GOOD["two rows"])
    built = again(tmp_path, two("with wire(TB): load(R3)\n    " + TWO, ONE))
    assert built.findings == []
    assert picks(built) == {"TB LS1:14 R1:A1": 1, "TB LS2:14 R2:A1": 2, "TB P R3:A1": 3}


# ── changes after the lock is written ───────────────────────────────────


def pump(*rows: str, sensors: str = "LS1 LS2 LS3 LS4 FS1", power: str = "power(DC_P)") -> str:
    """Return a pump panel with *rows* and the switches in *sensors*. Other PLC inputs are spare."""
    used = [s for s in sensors.split() if any(f"({s}," in row for row in rows)]
    names = "".join(f'    {s} = LimitSwitch("{s}")\n' for s in used)
    return (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        'MAIN = Location("Main")\n'
        'DC_P, DC_N = Rail.supply("24 VDC", neutral="0 VDC", volts="24vdc")\n'
        "with MAIN:\n"
        '    TB4 = Strip("TB4", T=Terminals(8))\n'
        f"{names}"
        '    X = [ControlRelay(f"X{n}").pin(Return, DC_N).spare("contact") for n in range(1, 7)]\n'
        'with Sheet("S"):\n'
        f"    with {power}:\n"
        + "".join(f"        {row}\n" for row in rows)
        + "".join(f"        load(X[{n}])\n" for n in range(6) if f"X[{n}]" not in " ".join(rows))
    )


def on(switch: str, x: int) -> str:
    """Return a row from *switch* through TB4 to the relay X*x*."""
    return f"with wire({switch}, TB4): load(X[{x - 1}])"


def key(switch: str, x: int) -> str:
    return f"TB4 {switch}:14 X{x}:A1"


THREE = [on("LS1", 1), on("LS2", 2), on("LS3", 3)]
LOCKED = {key("LS1", 1): 1, key("LS2", 2): 2, key("LS3", 3): 3}
REST = {key("LS2", 2): 2, key("LS3", 3): 3}


@pytest.mark.parametrize(
    ("rows", "after", "codes_"),
    [
        pytest.param(
            [on("FS1", 1), *THREE[1:], on("LS1", 5)],
            {**REST, key("FS1", 1): 4, key("LS1", 5): 5},
            ["lock-stale"],
            id="a switch moves and another takes its input",
        ),
        pytest.param(
            [on("LS4", 1), *THREE[1:], on("LS1", 5)],
            {**REST, key("LS4", 1): 4, key("LS1", 5): 5},
            ["lock-stale"],
            id="the same with another tag",
        ),
        pytest.param(
            [THREE[0], on("FS1", 2), on("LS2", 3), on("LS3", 4)],
            {key("LS1", 1): 1, key("FS1", 2): 4, key("LS2", 3): 5, key("LS3", 4): 6},
            ["lock-stale", "lock-stale"],
            id="a switch is inserted and the next two shift",
        ),
        pytest.param(
            [on("LS2", 1), on("LS1", 2), THREE[2]],
            {key("LS3", 3): 3, key("LS2", 1): 4, key("LS1", 2): 5},
            ["lock-stale", "lock-stale"],
            id="two switches swap",
        ),
        pytest.param(THREE[1:], REST, ["lock-stale"], id="a row is deleted"),
        pytest.param([on("FS1", 5), *THREE], {**LOCKED, key("FS1", 5): 4}, [], id="a row before"),
        pytest.param([*THREE, on("FS1", 5)], {**LOCKED, key("FS1", 5): 4}, [], id="a row after"),
        pytest.param(THREE[::-1], LOCKED, [], id="the rows in another order"),
        pytest.param(
            [on("FS1", 1), *THREE[1:]], LOCKED, ["lock-rewired"], id="a switch is renamed"
        ),
        pytest.param([on("LS1", 5), *THREE[1:]], LOCKED, ["lock-rewired"], id="a switch moves"),
    ],
)
def test_a_change_after_the_lock(
    tmp_path: Path, rows: list[str], after: dict[str, int], codes_: list[str]
) -> None:
    assert lock_of(tmp_path, pump(*THREE)) == LOCKED
    lock = tmp_path / "ferrule.lock"
    text = lock.read_text(encoding="utf-8")
    # The wire numbers are not what this tests.
    lock.write_text(text[text.index("[terminals]") :], encoding="utf-8")
    built = again(tmp_path, pump(*rows))
    assert picks(built) == after
    assert [(f.code, f.level) for f in built.findings] == [(c, "warning") for c in codes_]


def test_two_outputs_swap(tmp_path: Path) -> None:
    rows = ["with wire(LS1, TB4): load(X[0])", "with wire(LS2, TB4): load(X[1])"]
    lock_of(tmp_path, pump(*rows))
    swapped = pump(rows[0].replace("X[0]", "X[1]"), rows[1].replace("X[1]", "X[0]"))
    built = again(tmp_path, swapped)
    assert picks(built) == {key("LS1", 2): 3, key("LS2", 1): 4}
    assert [f.code for f in built.findings] == ["lock-stale", "lock-stale"]


def test_the_warnings_say_what_to_write_in_the_lock(tmp_path: Path) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[terminals]\n"TB4 LS9:14 X1:A1" = "7"\n"TB4 LS8:14" = "8"\n', encoding="utf-8")
    built = again(tmp_path, pump(*THREE))
    rewired = found(built.findings, "lock-rewired", lock, 2)
    stale = found(built.findings, "lock-stale", lock, 3)
    assert rewired.frames[0].label == "the wires on terminal 7 changed"
    assert rewired.hint.endswith('write its entry as "TB4 LS1:14 X1:A1" = "7"')
    assert stale.frames[0].label == "nothing in the drawing matches this entry"
    assert "write 8 in its new entry" in stale.hint
    assert picks(built) == {"TB4 LS9:14 X1:A1": 7, key("LS2", 2): 1, key("LS3", 3): 2}
    # After the edit that the hint gives, the warning is gone.
    text = lock.read_text(encoding="utf-8").replace("LS9:14", "LS1:14")
    lock.write_text(text.replace('"TB4 LS8:14" = "8"\n', ""), encoding="utf-8")
    built = again(tmp_path, pump(*THREE))
    assert built.findings == []
    assert picks(built)[key("LS1", 1)] == 7


def test_a_rail_in_common_is_not_enough(tmp_path: Path) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[terminals]\n"TB4 24 VDC X9:A1" = "1"\n', encoding="utf-8")
    built = again(tmp_path, pump("with wire(TB4): load(X[0])"))
    assert picks(built) == {"TB4 24 VDC X1:A1": 2}
    assert [f.code for f in built.findings] == ["lock-stale"]


# The rail "LS1:14" prints like the pin 14 of LS1. The lock holds the terminal of the rail's wire
# through TB to R1, and the rail's row then loads R4.
LIKE_A_PIN = (
    "from ferrule import *\n"
    "from ferrule.hardware.generic import *\n"
    'P, X, N1 = Rail.supply("P", "LS1:14", neutral="N1", volts="24vdc")\n'
    'with Location("Main"):\n'
    '    TB = Strip("TB", T=Terminals(4))\n'
    '    LS1 = LimitSwitch("LS1")\n'
    '    R = {n: ControlRelay(f"R{n}").pin(Return, N1).spare("contact") for n in (1, 4, 5)}\n'
    'with Sheet("S"):\n'
    "    with power(X):\n"
    "        with wire(TB): load(R[4])\n"
    "    with power(P):\n"
    "        load(R[1])\n"
    "        {row}\n"
)


@pytest.mark.parametrize(
    ("row", "after"),
    [
        pytest.param(
            "with wire(LS1): load(R[5])", {"TB LS1:14 R4:A1": 2}, id="the rail's row changes"
        ),
        pytest.param(
            "with wire(LS1, TB): load(R[5])",
            {"TB LS1:14 R4:A1": 2, "TB LS1:14 R5:A1": 3},
            id="and a row from the pin LS1:14 is added",
        ),
    ],
)
def test_a_text_that_a_rail_and_a_pin_print_names_neither(
    tmp_path: Path, row: str, after: dict[str, int]
) -> None:
    # The entry may mean the rail or the pin, so it stays stale and keeps terminal 1. The new
    # row from the pin does not take the entry, and the rail's wire keeps the pick that it had
    # before that row.
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[terminals]\n"TB LS1:14 R1:A1" = "1"\n', encoding="utf-8")
    _, built = build_all(tmp_path, LIKE_A_PIN.replace("{row}", row))
    assert picks(built) == after
    stale = found(built.findings, "lock-stale", lock, 2)
    assert stale.frames[0].label == "nothing in the drawing matches this entry"
    assert sorted(f.code for f in built.findings) == ["lock-stale", "name-colon"]


# The lock holds the terminal of the wire from the pin 14 of "Tank LS1" through TB. That row no
# longer passes TB, and a new row runs from the pin 14 of LS1 through TB.
INSIDE = (
    "from ferrule import *\n"
    "from ferrule.hardware.generic import *\n"
    'P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")\n'
    'with Location("Main"):\n'
    '    TB = Strip("TB", T=Terminals(4))\n'
    '    LSA = LimitSwitch("Tank LS1")\n'
    '    LS1 = LimitSwitch("LS1")\n'
    '    R = {n: ControlRelay(f"R{n}").pin(Return, N1).spare("contact") for n in (1, 2)}\n'
    'with Sheet("S"):\n'
    "    with power(P):\n"
    "        with wire(LSA): load(R[1])\n"
    "        with wire(LS1, TB): load(R[2])\n"
)


def test_a_pin_inside_a_longer_end_of_a_key_is_not_named(tmp_path: Path) -> None:
    # In the key, LS1:14 is part of "Tank LS1:14", so the entry names no pin of LS1. It stays
    # stale and keeps terminal 1, and the wire from LS1 gets a terminal of its own.
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[terminals]\n"TB Tank LS1:14 R1:A1" = "1"\n', encoding="utf-8")
    _, built = build_all(tmp_path, INSIDE)
    assert picks(built) == {"TB LS1:14 R2:A1": 2}
    found(built.findings, "lock-stale", lock, 2)
    assert [f.code for f in built.findings] == ["lock-stale"]


# Each of these names has a space. The strip "TB" begins as "TB 1" does.
SPACES = panel(
    'TB = Strip("TB", T=Terminals(3), P=Bank(2))\n'
    'TB1 = Strip("TB 1", T=Terminals(3), P=Bank(2))\n'
    '(L,) = Rail.supply("24 VAC")\n'
    'SOL1 = ControlRelay("SOL 1").pin(Return, N1).spare("contact")\n'
    f'LS1 = LimitSwitch("LS 1")\n{R1N}\n{R2N}\n{R3N}',
    "with power(L): feed(TB1.P)\nwith power(TB1.P):\n    with wire(TB): load(SOL1)\n"
    "    with wire(LS1, TB1): load(R1)\nwith power(L):\n    with wire(TB1): load(R2)\n"
    "    with wire(TB): load(R3)",
)


def test_names_with_a_space(tmp_path: Path) -> None:
    before = lock_of(tmp_path, SPACES)
    assert before["TB 24 VAC R3:A1"] == 2 and before["TB 1 LS 1:14 R1:A1"] == 1
    built = again(tmp_path, SPACES)
    # The lone line is a supply-one-line info: nothing measures a voltage on it.
    assert ([f.code for f in built.findings], picks(built)) == (["supply-one-line"], before)
    assert not ferrule.write_lock(built)


def test_new_picks_follow_the_order_of_the_files(tmp_path: Path) -> None:
    head, rows = pump(*THREE).split('with Sheet("S"):\n')
    (tmp_path / "decl.py").write_text(head, encoding="utf-8")
    block = "from decl import *\nwith Sheet({!r}):\n    with power(DC_P):\n        {}\n"
    rest = rows[rows.index("        load") :]
    (tmp_path / "zfirst.py").write_text(block.format("1", THREE[0]), encoding="utf-8")
    second = block.format("2", THREE[1] + "\n        " + THREE[2]) + rest
    (tmp_path / "asecond.py").write_text(second, encoding="utf-8")
    built = again(tmp_path, "from zfirst import *\nfrom asecond import *\n")
    assert built.findings == []
    assert picks(built) == LOCKED


def test_too_few_terminals(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, two(ONE, TWO, size=1), "panel.py")
    finding = found(built.findings, "strip-too-small", path, 15)
    assert (finding.level, caret_text(finding)) == ("warning", "TB")
    assert finding.problem == "TB has no free terminal for 1 row."
    assert codes(built) == [("strip-too-small", 15)]
    assert {("LS1:14", "TB:1", "1"), ("LS2:14", "TB", "2"), ("TB", "R2:A1", "2")} <= wires(built)
    assert ferrule.new_terminals(built) == {"TB LS1:14 R1:A1": "1"}


# ── a bank ──────────────────────────────────────────────────────────────


def test_two_wires_on_each_terminal_of_a_bank(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, BANK, "panel.py")
    assert built.findings == []
    assert picks(built) == {
        "TB:P P": 1,
        "TB:P R1:A1": 1,
        "TB:P R2:A1": 2,
        "TB:P R3:A1": 2,
        "TB:N N1": 3,
        "TB:N R1:A2": 3,
        "TB:N R2:A2": 4,
        "TB:N R3:A2": 4,
    }


def test_a_full_bank_uses_a_bank_that_is_joined_to_it(tmp_path: Path) -> None:
    # The comb takes a place on terminals 2 and 3.
    combed = lock_of(tmp_path, COMBED)
    assert [combed[f"TB:A {end}"] for end in ("P", "R1:A1", "R2:A1", "LS1:13", "LS2:13")] == [
        1,
        1,
        2,
        3,
        4,
    ]


def test_a_wire_between_banks_stays_on_both(tmp_path: Path) -> None:
    wired = lock_of(tmp_path, WIRED)
    assert (wired["TB:A TB:B"], wired["TB:B TB:A"]) == (1, 3)
    assert [wired[f"TB:A {end}"] for end in ("P", "R1:A1", "R2:A1", "LS1:13", "LS2:13")] == [
        1,
        2,
        2,
        3,
        4,
    ]


def test_a_full_bank(tmp_path: Path) -> None:
    # Nothing joins the two banks, so the bank B has no wire.
    path, built = build_text(tmp_path, SEPARATE, "panel.py")
    assert codes(built) == [("strip-too-small", 18)]
    finding = found(built.findings, "strip-too-small", path, 18)
    assert finding.problem == "TB:A has no room for 1 wire."
    assert ("TB:A", "LS2:13", "P") in wires(built)
    assert list(picks(built).values()) == [1, 1, 2, 2]


# ── the lock ────────────────────────────────────────────────────────────

TERMINALS = '[terminals]\n"TB LS1:14 R1:A1" = {a}\n"TB LS2:14 R2:A1" = {b}\n'
NAMES_3 = two(ONE, TWO).replace("load(R3)", "with wire(TB[3]): load(R3)")


@pytest.mark.parametrize(
    ("text", "a", "b", "line", "number"),
    [
        (two(ONE, TWO), '"4"', '"9"', 3, "9"),
        (two(ONE, TWO), '"4"', "4", 3, "4"),
        (two(ONE, TWO), '"4"', '"x"', 3, "x"),
        (NAMES_3, '"3"', '"1"', 2, "3"),
    ],
)
def test_a_terminal_in_the_lock_that_cannot_be_used(
    tmp_path: Path, text: str, a: str, b: str, line: int, number: str
) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text(TERMINALS.format(a=a, b=b), encoding="utf-8")
    _, built = build_text(tmp_path, text, "panel.py")
    label = found(built.findings, "lock-terminal", lock, line).frames[0].label
    assert label == f"the build cannot use terminal {number}"
    assert [f.code for f in built.errors] == ["lock-terminal"]


@pytest.mark.parametrize(
    "entry", ['"TB:P P" = "3"', '"TB:P R1:A1" = "2"\n"TB:P R2:A1" = "2"\n"TB:P P" = "2"']
)
def test_a_bank_terminal_in_the_lock_that_cannot_be_used(tmp_path: Path, entry: str) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text(f"[terminals]\n{entry}\n", encoding="utf-8")
    _, built = build_text(tmp_path, BANK, "panel.py")
    (error,) = built.errors
    assert error.code == "lock-terminal"
    assert caret_text(error) == "TB:P P"


@pytest.mark.parametrize(
    "line", ['"TB LS1:14" = ""', '"TB LS1:14" = 1.5', '"TB LS1:14" = true', '"TB" = "1"', "x = 0"]
)
def test_a_terminal_in_the_lock_that_is_not_one(tmp_path: Path, line: str) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text(f"[terminals]\n{line}\n", encoding="utf-8")
    _, built = build_text(tmp_path, GOOD["two rows"], "panel.py")
    found(built.findings, "lock-value", lock, 2)
    assert not ferrule.write_lock(built)


def test_a_lock_that_cannot_take_new_terminals(tmp_path: Path) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text('terminals = { "TB LS1:14 R1:A1" = "4" }\n', encoding="utf-8")
    _, built = build_text(tmp_path, GOOD["two rows"], "panel.py")
    finding = found(built.findings, "lock-layout", lock, 1)
    assert finding.frames[0].label == "can't add 1 new terminal here"
    assert picks(built) == {"TB LS1:14 R1:A1": 4, "TB LS2:14 R2:A1": 1}


def test_build_writes_the_terminals_only_without_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    path.write_text(GOOD["two rows"].replace("    load(R3)\n", ""), encoding="utf-8")
    assert main(["build", str(path)]) == 1
    assert not lock.exists()
    path.write_text(GOOD["two rows"], encoding="utf-8")
    assert main(["build", str(path)]) == 0
    assert "2 new numbers, 2 new terminals." in capsys.readouterr().out
    text = lock.read_text(encoding="utf-8")
    assert text.endswith('\n\n[terminals]\n"TB LS1:14 R1:A1" = "1"\n"TB LS2:14 R2:A1" = "2"\n')
    assert main(["build", str(path)]) == 0
    assert lock.read_text(encoding="utf-8") == text


# ── mistakes ────────────────────────────────────────────────────────────


def test_two_bare_strips_with_the_same_ends(tmp_path: Path) -> None:
    # TB stands between TA and TC in both rows.
    text = THROUGH.replace(R1N, f"{R1N}\n    {R2N}\n    {LS2}").replace(
        "load(R1)", "load(R1)\n        with wire(LS2, TA, TB, TC): load(R2)"
    )
    path, built = build_text(tmp_path, text, "panel.py")
    (finding,) = built.findings
    assert (finding.code, caret_text(finding), len(finding.frames)) == ("bare-strip", "TB", 2)
    # The hint lists the terminals, and does not pick one.
    assert finding.hint == "name one terminal or bank in each one: TB.P, TB[1] to TB[2]"


@pytest.mark.parametrize(
    ("row", "code"),
    [
        ('with wire(LS1, TB("5")): load(R1)', "label-point"),
        ("with wire(LS1): feed(TB)\n    load(R1)", "bare-strip"),
        ("with wire(LS1, ~TB): load(R1)", "nc-point"),
        ("with wire(Or(LS1, TB)): load(R1)", "bypassed"),
        (
            "with wire(LS1, TB):\n        load(R1)\n        with wire(TB[2]): load(R1)",
            "terminal-full",
        ),
    ],
)
def test_mistakes_with_a_bare_strip(tmp_path: Path, row: str, code: str) -> None:
    _, built = build_any(tmp_path, two(row, TWO))
    # Too many wires on a terminal is a warning.
    level = built.warnings if code == "terminal-full" else built.errors
    assert [f.code for f in level] == [code]
