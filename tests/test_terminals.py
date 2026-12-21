"""Picking terminals: a wire on a bank and the picks in the lock, and a row that names a whole strip.

test_resolve.py builds the texts in GOOD with their rows in other orders.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_text, caret_text, codes, found
from test_ret import LS1, R1, R2, R3, panel
from test_strips import LS2, R1N, R2N, build_any, wires

import ferrule
from ferrule.built import BuiltProject
from ferrule.cli import main

R3N = R3.replace(".spare", ".pin(Return, N1).spare")
DEVICES = f"{LS1}\n{LS2}\n{R1N}\n{R2N}\n{R3N}"
HEAD = "with power(P):\n"


def strip(items: str, rows: str, after: str = "") -> str:
    return panel(f'TB = Strip("TB", {items})\n{DEVICES}', rows, after)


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
# The row goes through a terminal of each of three strips, and then through a bank.
THROUGH = panel(
    f'TA, TB, TC = [Strip(t, T=Terminals(2), P=Bank(2)) for t in ("TA", "TB", "TC")]\n{LS1}\n{R1N}',
    "with power(P): feed(TB.P)\nwith power(TB.P):\n"
    "    with wire(LS1, TA[1], TB[1], TC[1]): load(R1)",
)
# The rows name the separate terminals 3 and 4 beside the bank.
NAMED = strip(
    "P=Bank(2), T=Terminals(2)",
    "with power(P): feed(TB.P)\nwith power(TB.P):\n    with wire(LS1, TB[3]): load(R1)\n"
    "    with wire(LS2, TB[4]): load(R2)\n    load(R3)",
)
GOOD = {
    "bank": BANK,
    "a bank and named terminals": NAMED,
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


def test_a_row_passes_through_several_strips(tmp_path: Path) -> None:
    assert lock_of(tmp_path, THROUGH) == {"TB:P P": 3, "TB:P LS1:13": 3}
    built = again(tmp_path, THROUGH)
    ends = [("LS1:14", "TA:1"), ("TA:1", "TB:1"), ("TB:1", "TC:1"), ("TC:1", "R1:A1")]
    assert set(ends) <= {(a, b) for a, b, _ in wires(built)}


# Each of these names has a space. The bank of the strip "TB" begins as that of "TB 1" does.
SPACES = panel(
    'TB = Strip("TB", T=Terminals(3), P=Bank(2))\n'
    'TB1 = Strip("TB 1", T=Terminals(3), P=Bank(2))\n'
    'SOL1 = ControlRelay("SOL 1").pin(Return, N1).spare("contact")\n'
    f'LS1 = LimitSwitch("LS 1")\n{R1N}\n{R2N}\n{R3N}',
    "with power(P): feed(TB1.P)\nwith power(P): feed(TB.P)\n"
    "with power(TB1.P):\n    load(SOL1)\n    with wire(LS1): load(R1)\n"
    "with power(TB.P):\n    load(R2)\n    load(R3)",
)


def test_names_with_a_space(tmp_path: Path) -> None:
    before = lock_of(tmp_path, SPACES)
    assert before["TB 1:P SOL 1:A1"] == 4 and before["TB:P R3:A1"] == 5
    built = again(tmp_path, SPACES)
    assert (built.findings, picks(built)) == ([], before)
    assert not ferrule.write_lock(built)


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
    "line",
    ['"TB:P P" = ""', '"TB:P P" = 1.5', '"TB:P P" = true', '"TB:P" = "1"', "x = 0"],
)
def test_a_terminal_in_the_lock_that_is_not_one(tmp_path: Path, line: str) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text(f"[terminals]\n{line}\n", encoding="utf-8")
    _, built = build_text(tmp_path, BANK, "panel.py")
    found(built.findings, "lock-value", lock, 2)
    assert not ferrule.write_lock(built)


def test_an_entry_for_a_strip_matches_nothing(tmp_path: Path) -> None:
    # A row never names a whole strip, so an entry keyed by the strip alone keys no wire.
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[terminals]\n"TB LS1:14 R1:A1" = "1"\n', encoding="utf-8")
    _, built = build_text(tmp_path, BANK, "panel.py")
    stale = found(built.findings, "lock-stale", lock, 2)
    assert stale.frames[0].label == "nothing in the drawing matches this entry"
    assert [f.code for f in built.findings] == ["lock-stale"]


def test_a_lock_that_cannot_take_new_terminals(tmp_path: Path) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text('terminals = { "TB:P P" = "2" }\n', encoding="utf-8")
    _, built = build_text(tmp_path, BANK, "panel.py")
    finding = found(built.findings, "lock-layout", lock, 1)
    assert finding.frames[0].label == "can't add 7 new terminals here"
    assert picks(built)["TB:P P"] == 2


def test_build_writes_the_terminals_only_without_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    path.write_text(BANK.replace("        load(R3)\n", ""), encoding="utf-8")
    assert main(["build", str(path)]) == 1
    assert not lock.exists()
    path.write_text(BANK, encoding="utf-8")
    assert main(["build", str(path)]) == 0
    assert "8 new terminals." in capsys.readouterr().out
    text = lock.read_text(encoding="utf-8")
    assert text.endswith('"TB:N R3:A2" = "4"\n')
    assert main(["build", str(path)]) == 0
    assert lock.read_text(encoding="utf-8") == text


# ── a row that names a whole strip ──────────────────────────────────────

# The second row names TB[4], so the hint of the first leaves it out.
NAMES_4 = "with wire(LS2, TB[4]): load(R2)\n    load(R3)"
STRIP_ROWS = {
    "wire": (
        "with wire(LS1, TB): load(R1)",
        "names a strip, and a row names one terminal or a bank",
    ),
    "feed": (
        "with wire(LS1): feed(TB)\n    load(R1)",
        "names a strip, and a row ends on one terminal",
    ),
    "Or": (
        "with wire(Or(LS1, TB)): load(R1)",
        "names a strip, and a row names one terminal or a bank",
    ),
    "parentheses": (
        "with wire((TB[1], TB)): ...",
        "names a strip, and each line needs a place of its own",
    ),
}


@pytest.mark.parametrize(("row", "label"), STRIP_ROWS.values(), ids=STRIP_ROWS)
def test_a_row_that_names_a_whole_strip_is_an_error(tmp_path: Path, row: str, label: str) -> None:
    path, built = build_any(
        tmp_path, strip("P=Bank(2), T=Terminals(4)", f"{HEAD}    {row}\n    {NAMES_4}")
    )
    finding = found(built.findings, "bare-strip", path, 14)
    assert (finding.level, caret_text(finding), finding.frames[0].label) == ("error", "TB", label)
    assert finding.hint == "name a bank or a free terminal: TB.P, TB[3], TB[5], TB[6]"


@pytest.mark.parametrize(
    ("block", "label"),
    [
        ("with power(TB):", "names a strip, and a circuit starts from one terminal"),
        ("with power(P, ret=TB):", "names a strip, and ret= names one point"),
    ],
    ids=["power", "ret"],
)
def test_a_power_that_names_a_whole_strip_is_an_error(
    tmp_path: Path, block: str, label: str
) -> None:
    path, built = build_any(tmp_path, strip("T=Terminals(2)", f"{block}\n    load(R1)"))
    finding = found(built.findings, "bare-strip", path, 13)
    assert (caret_text(finding), finding.frames[0].label) == ("TB", label)
    assert finding.hint == "name a free terminal: TB[1], TB[2]"


def test_the_hint_leaves_out_a_spare_terminal_and_cuts_a_long_list(tmp_path: Path) -> None:
    text = strip("T=Terminals(12)).spare(1", f"{HEAD}    with wire(LS1, TB): load(R1)")
    path, built = build_any(tmp_path, text)
    finding = found(built.findings, "bare-strip", path, 14)
    listed = ", ".join(f"TB[{n}]" for n in range(2, 10))
    assert finding.hint == f"name a free terminal: {listed}. TB has 11 free terminals"


def test_the_hint_for_a_strip_whose_terminals_are_all_named(tmp_path: Path) -> None:
    text = strip("T=Terminals(1)", f"{HEAD}    with wire(LS1, TB): load(R1)\n    {NAMES_4}")
    path, built = build_any(tmp_path, text.replace("TB[4]", "TB[1]"))
    finding = found(built.findings, "bare-strip", path, 14)
    assert (
        finding.hint == "add a group of Terminals(...) to TB, because rows name all its terminals"
    )


@pytest.mark.parametrize(
    ("ref", "hint"),
    [
        ("TB.P[2]", "write TB[2] for terminal 2, or TB.P for any terminal of the bank"),
        ("TB.P[3]", "write TB.P"),
    ],
    ids=["a terminal of the bank", "a terminal outside the bank"],
)
def test_an_index_after_a_bank(tmp_path: Path, ref: str, hint: str) -> None:
    text = strip("P=Bank(2), T=Terminals(2)", f"{HEAD}    with wire(LS1, {ref}): load(R1)")
    path, built = build_any(tmp_path, text)
    finding = found(built.findings, "unknown-part", path, 14)
    assert (caret_text(finding), finding.frames[0].label) == (ref, "TB.P takes no index")
    assert finding.hint == hint


# ── a run of terminals ──────────────────────────────────────────────────

MOTOR = """\
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
with Location("Main"):
    MTR1 = Motor("MTR1").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire({run}): load(MTR1)
"""


def test_a_run_names_the_terminals_from_the_first_to_the_last(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, MOTOR.format(run='TB["2..4"]'), "panel.py")
    _, listed = build_text(tmp_path, MOTOR.format(run="TB[2, 3, 4]"), "panel.py")
    assert built.errors == []
    assert wires(built) == wires(listed)
    assert {("L1", "TB:2"), ("L2", "TB:3"), ("L3", "TB:4")} <= {(a, b) for a, b, _ in wires(built)}


@pytest.mark.parametrize(
    ("run", "label", "hint"),
    [
        ('TB["4..2"]', '"4..2" counts down', 'write the low end first: TB["2..4"]'),
        ('TB["3..5"]', "TB has no TB[5]", "name one terminal or bank: TB[1] to TB[4]"),
    ],
    ids=["counts down", "past the end"],
)
def test_a_run_with_a_mistake(tmp_path: Path, run: str, label: str, hint: str) -> None:
    path, built = build_any(tmp_path, MOTOR.format(run=run))
    finding = found(built.findings, "unknown-part", path, 10)
    assert (caret_text(finding), finding.frames[0].label, finding.hint) == (run, label, hint)
