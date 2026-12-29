"""Picking terminals on a bank, the picks in the lock, a row that names a whole strip, and runs.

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
from ferrule.ids import BankId, PinId, RailId, TerminalId
from ferrule.lock import new_terminals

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
    "with power(TB.A):\n    load(R1)\n    load(R2)\n    with wire(LS1.no): load(R3)\n"
    "    with wire(LS2.no): load(R3)"
)
COMBED = strip("A=Bank(2), J=Comb(), B=Bank(2)", SPILL.format(join=""))
WIRED = strip("A=Bank(2), B=Bank(2)", SPILL.format(join="with power(TB.A): feed(TB.B)\n"))
SEPARATE = strip("A=Bank(2), B=Bank(2)", SPILL.format(join=""))
# The row goes through a terminal of each of three strips, and then through a bank.
THROUGH = panel(
    f'TA, TB, TC = [Strip(t, T=Terminals(2), P=Bank(2)) for t in ("TA", "TB", "TC")]\n{LS1}\n{R1N}',
    "with power(P): feed(TB.P)\nwith power(TB.P):\n"
    "    with wire(LS1.no, TA[1], TB[1], TC[1]): load(R1)",
)
# The rows name the separate terminals 3 and 4 beside the bank.
NAMED = strip(
    "P=Bank(2), T=Terminals(2)",
    "with power(P): feed(TB.P)\nwith power(TB.P):\n    with wire(LS1.no, TB[3]): load(R1)\n"
    "    with wire(LS2.no, TB[4]): load(R2)\n    load(R3)",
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
    "with power(TB1.P):\n    load(SOL1)\n    with wire(LS1.no): load(R1)\n"
    "with power(TB.P):\n    load(R2)\n    load(R3)",
)


def test_names_with_a_space(tmp_path: Path) -> None:
    before = lock_of(tmp_path, SPACES)
    assert before["TB 1:P SOL 1:A1"] == 4 and before["TB:P R3:A1"] == 5
    built = again(tmp_path, SPACES)
    assert (built.findings, picks(built)) == ([], before)
    assert not ferrule.write_lock(built)


def test_a_lock_key_matches_a_whole_wire_across_all_strips(tmp_path: Path) -> None:
    # The key can be split after TB:P or after TB:P X:Q. The longer prefix
    # belongs to a different strip, which at first has no wire.
    text = """from ferrule import *
P, N = Rail.supply("X:Q N", "N", volts="24vdc")
with Location("Main"):
    A = Strip("TB", P=Bank(2))
    B = Strip("TB:P X", Q=Bank(2))
with Sheet("S"):
    with power(P): feed(A.P)
"""
    (tmp_path / "ferrule.lock").write_text('[terminals]\n"TB:P X:Q N" = "2"\n', encoding="utf-8")
    _, first = build_any(tmp_path, text)
    assert not first.errors
    assert [(t.strip, t.number, t.origin) for t in first.terminals] == [("TB", 2, "lock")]
    _, both = build_any(tmp_path, text + "    with power(N): feed(B.Q)\n")
    assert [f.code for f in both.errors] == ["lock-terminal"]
    assert {t.strip for t in both.terminals if t.origin == "unkeyed"} == {"TB", "TB:P X"}


# ── a bank ──────────────────────────────────────────────────────────────


def colliding(size: int, reverse: bool = False) -> str:
    # A rail and a relay pin print alike. Their wires each need a place on the bank.
    rows = ["    with power(P): feed(TB.P)", "    with power(TB.P, ret=N): load(R1)"]
    if reverse:
        rows.reverse()
    return (
        f"""from ferrule import *
from ferrule.hardware.generic import ControlRelay
P, N = Rail.supply("R1:A1", "N", volts="24vdc")
with Location("Main"):
    TB = Strip("TB", P=Bank({size}, wires=1))
    R1 = ControlRelay("R1").spare("contact")
with Sheet("S"):
"""
        + "\n".join(rows)
        + "\n"
    )


@pytest.mark.parametrize("size", [1, 2])
@pytest.mark.parametrize("reverse", [False, True])
def test_two_wires_with_one_lock_spelling_each_use_a_place(
    tmp_path: Path, size: int, reverse: bool
) -> None:
    _, built = build_any(tmp_path, colliding(size, reverse))
    assert not built.errors
    assert len(built.terminals) == size
    assert [f.code for f in built.warnings].count("strip-too-small") == 2 - size
    (warning,) = [f for f in built.warnings if f.code == "lock-terminal"]
    assert "TB:P R1:A1" in warning.problem
    assert {frame.where.line for frame in warning.frames} == {8, 9}
    # The lock has no way to name just one, even when the other found no room.
    assert new_terminals(built) == {}
    ferrule.write_lock(built)
    assert "TB:P R1:A1" not in (tmp_path / "ferrule.lock").read_text(encoding="utf-8")
    if size == 2:
        ends = {end for w in built.wires if w.kind == "wire" for end in (w.start, w.end)}
        assert {
            RailId("R1:A1"),
            PinId("R1", "A1"),
            TerminalId("TB", "1"),
            TerminalId("TB", "2"),
        } <= ends
        assert BankId("TB", "P") not in ends


MIXED_KEYS = (
    colliding(3).replace(
        'with Sheet("S"):', '    R2 = ControlRelay("R2").spare("contact")\nwith Sheet("S"):'
    )
    + "    with power(TB.P, ret=N): load(R2)\n"
)


def test_a_unique_pick_on_the_same_bank_still_round_trips(tmp_path: Path) -> None:
    path, built = build_any(tmp_path, MIXED_KEYS)
    assert not built.errors
    assert new_terminals(built) == {"TB:P R2:A1": "3"}
    assert ferrule.write_lock(built)
    again = ferrule.build(ferrule.record(path))
    assert not again.errors
    assert [(t.key, t.number) for t in again.terminals if t.origin == "lock"] == [("TB:P R2:A1", 3)]
    assert again.wires == built.wires
    assert not ferrule.write_lock(again)


def test_a_lock_entry_for_two_bank_wires_cannot_choose_between_them(tmp_path: Path) -> None:
    lock = tmp_path / "ferrule.lock"
    original = '[terminals]\n"TB:P R1:A1" = "2"\n'
    lock.write_text(original, encoding="utf-8")
    _, built = build_any(tmp_path, MIXED_KEYS)
    (error,) = built.errors
    assert error.code == "lock-terminal" and caret_text(error) == "TB:P R1:A1"
    assert error.hint.endswith(
        f'and delete the entry with ferrule unlock "{built.file}" --table terminals "TB:P R1:A1"'
    )
    assert "lock-stale" not in {f.code for f in built.findings}
    assert len(built.terminals) == 3 and all(t.origin != "lock" for t in built.terminals)
    assert new_terminals(built) == {"TB:P R2:A1": "3"}
    assert not ferrule.write_lock(built)
    assert lock.read_text(encoding="utf-8") == original


def test_a_wrong_entry_for_one_wire_does_not_stop_the_other_picks(tmp_path: Path) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[terminals]\n"TB:P R2:A1" = "9"\n', encoding="utf-8")
    text = MIXED_KEYS.replace('Rail.supply("R1:A1"', 'Rail.supply("P"')
    _, built = build_any(tmp_path, text)
    assert [f.code for f in built.errors] == ["lock-terminal"]
    # The build writes no lock after an error, but the pick is in the lock that fits it.
    assert '"TB:P R1:A1"' in str(built.lock_after)
    assert not ferrule.write_lock(built)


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
    assert codes(built) == [("strip-too-small", 18), ("ends-meet", 18)]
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
    assert stale.hint == (
        "write TB[1] in the row, because a row names a terminal, and delete the entry with "
        f'ferrule unlock "{built.file}" --table terminals "TB LS1:14 R1:A1"'
    )
    assert [f.code for f in built.findings] == ["lock-stale"]


def test_a_lock_that_cannot_take_new_terminals(tmp_path: Path) -> None:
    lock = tmp_path / "ferrule.lock"
    lock.write_text('terminals = { "TB:P P" = "2" }\n', encoding="utf-8")
    _, built = build_text(tmp_path, BANK, "panel.py")
    finding = found(built.findings, "lock-layout", lock, 1)
    assert finding.frames[0].label == "can't write 7 terminals here"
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
NAMES_4 = "with wire(LS2.no, TB[4]): load(R2)\n    load(R3)"
STRIP_ROWS = {
    "wire": (
        "with wire(LS1.no, TB): load(R1)",
        "names a strip, and a row names one terminal or a bank",
    ),
    "feed": (
        "with wire(LS1.no): feed(TB)\n    load(R1)",
        "names a strip, and a row ends on one terminal",
    ),
    "Or": (
        "with wire(Or(LS1.no, TB)): load(R1)",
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
    text = strip("T=Terminals(12)).spare(1", f"{HEAD}    with wire(LS1.no, TB): load(R1)")
    path, built = build_any(tmp_path, text)
    finding = found(built.findings, "bare-strip", path, 14)
    listed = ", ".join(f"TB[{n}]" for n in range(2, 10))
    assert finding.hint == f"name a free terminal: {listed}. TB has 11 free terminals"


def test_the_hint_for_a_strip_whose_terminals_are_all_named(tmp_path: Path) -> None:
    text = strip("T=Terminals(1)", f"{HEAD}    with wire(LS1.no, TB): load(R1)\n    {NAMES_4}")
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
    text = strip("P=Bank(2), T=Terminals(2)", f"{HEAD}    with wire(LS1.no, {ref}): load(R1)")
    path, built = build_any(tmp_path, text)
    finding = found(built.findings, "unknown-part", path, 14)
    assert (caret_text(finding), finding.frames[0].label) == (ref, "TB.P takes no index")
    assert finding.hint == hint


def test_an_index_after_a_core(tmp_path: Path) -> None:
    cable = 'CBL3 = Cable("CBL3", cores=["BN", "BU"], ends=(MAIN, MAIN))\n'
    text = strip("T=Terminals(2)", f"{HEAD}    with wire(LS1.no, CBL3.BN[2]): load(R1)")
    path, built = build_any(tmp_path, text.replace("with MAIN:\n", f"{cable}with MAIN:\n", 1))
    finding = found(built.findings, "unknown-part", path, 15)
    assert (caret_text(finding), finding.frames[0].label) == (
        "CBL3.BN[2]",
        "CBL3.BN takes no index",
    )
    assert finding.hint == "write CBL3.BN"


def test_the_hint_names_the_terminal_of_a_group_of_one_by_the_group(tmp_path: Path) -> None:
    text = strip(
        "P=Bank(2), V24=Terminals(1), T=Terminals(2)", f"{HEAD}    with wire(LS1.no, TB): load(R1)"
    )
    path, built = build_any(tmp_path, text)
    finding = found(built.findings, "bare-strip", path, 14)
    assert finding.hint == "name a bank or a free terminal: TB.P, TB.V24, TB[4], TB[5]"


def test_a_terminal_that_a_row_with_a_mistake_names_is_not_free(tmp_path: Path) -> None:
    # Once TB[99] is fixed, the second row lands on TB[2] again.
    rows = "with wire(LS1.no, TB): load(R1)\n    with wire(LS2.no, TB[2], TB[99]): load(R2)\n    load(R3)"
    path, built = build_any(tmp_path, strip("T=Terminals(4)", f"{HEAD}    {rows}"))
    finding = found(built.findings, "bare-strip", path, 14)
    assert finding.hint == "name a free terminal: TB[1], TB[3], TB[4]"


@pytest.mark.parametrize(
    ("item", "code", "hint"),
    [
        ("~TB", "nc-point", "remove the ~ and name one terminal of TB"),
        ('TB("5")', "label-point", "name one terminal of TB, and number the wire where it leaves"),
    ],
    ids=["~", "a wire number"],
)
def test_a_mistake_on_a_whole_strip_never_says_to_write_it(
    tmp_path: Path, item: str, code: str, hint: str
) -> None:
    text = strip("T=Terminals(2)", f"{HEAD}    with wire(LS1.no, {item}): load(R1)")
    path, built = build_any(tmp_path, text)
    assert found(built.findings, code, path, 14).hint.startswith(hint)
    assert (
        found(built.findings, "bare-strip", path, 14).hint == "name a free terminal: TB[1], TB[2]"
    )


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
        (
            'TB["3..5"]',
            "TB has no TB[5]",
            "name one terminal or bank for each line, in parentheses: TB[1] to TB[4]",
        ),
    ],
    ids=["counts down", "past the end"],
)
def test_a_run_with_a_mistake(tmp_path: Path, run: str, label: str, hint: str) -> None:
    path, built = build_any(tmp_path, MOTOR.format(run=run))
    finding = found(built.findings, "unknown-part", path, 10)
    assert (caret_text(finding), finding.frames[0].label, finding.hint) == (run, label, hint)


def test_a_run_says_what_the_tuple_of_its_numbers_says(tmp_path: Path) -> None:
    # Two terminals stand at each position, so a number names none of them.
    leveled = MOTOR.replace(
        'Strip("TB", T=Terminals(4))', 'Strip("TB", S=Terminals(3, level=2), T=Terminals(3))'
    )
    said = []
    for run in ('TB["1..3"]', "TB[1, 2, 3]"):
        path, built = build_any(tmp_path, leveled.format(run=run))
        finding = found(built.findings, "unknown-part", path, 10)
        said.append((finding.frames[0].label, finding.hint))
    assert said[0] == said[1]
    assert "level" in said[0][1], said[0]


@pytest.mark.parametrize(
    ("terminals", "hint"),
    [
        (4, "the row has 3 lines, so name a place for each: (TB[1], TB[2], TB[3])"),
        (
            2,
            "the row has 3 lines, and TB has 2 free places, so add a group of Terminals(...) to TB",
        ),
    ],
    ids=["room", "too few"],
)
def test_a_row_of_several_lines_that_names_a_whole_strip(
    tmp_path: Path, terminals: int, hint: str
) -> None:
    text = MOTOR.format(run="TB").replace("Terminals(4)", f"Terminals({terminals})")
    path, built = build_any(tmp_path, text)
    assert found(built.findings, "bare-strip", path, 10).hint == hint
