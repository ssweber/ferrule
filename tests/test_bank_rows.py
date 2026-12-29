"""The wires of a row at a bank share one terminal, also beside single wires (terminals.py)."""

from __future__ import annotations

from pathlib import Path

import pytest
from bank_shapes import _drawing, _sheets, random_banks
from terminal_faults import faults
from test_terminals import again
from ways import STYLES

from ferrule.built import BuiltProject

_FEW = "A=Bank(4)"
_LOADS = "TB.A > N / load(R1) / load(R2) / load(R3) / load(R4)"
_AFTER = "P > N / with wire(TB.A, LS1.no): load(R1) / with wire"
# The strip TB, the rows of a sheet, and the pins that the wires at each name go to.
ROWS: dict[str, tuple[str, str, list[str]]] = {
    "a row below as many loads as terminals": (
        _FEW,
        f"{_LOADS} / P > N / with wire(LS1.no, TB.A): load(R5)",
        ["LS1:14 R5:A1"],
    ),
    "a row below two loads on two terminals": (
        "A=Bank(2)",
        "TB.A > N / load(R1) / load(R2) / P > N / with wire(LS1.no, TB.A): load(R5)",
        ["LS1:14 R5:A1"],
    ),
    "a row from the rail to an Or, below the loads": (
        _FEW,
        f"{_LOADS} / P > N / with wire(TB.A, Or(LS1.no, LS2.no)): load(R5)",
        ["P LS1:13"],
    ),
    "a second row from the rail, to an Or": (
        _FEW,
        f"{_AFTER}(TB.A, Or(LS3.no, LS4.no)): load(R2)",
        ["P LS1:13", "LS3:13 LS4:13"],
    ),
    "a second row from the rail, to two loads": (
        _FEW,
        f"{_AFTER}(TB.A): /     load(R3) /     load(R4)",
        ["P LS1:13", "R3:A1 R4:A1"],
    ),
    "a third row from the rail, whose wire lands at the first": (
        "A=Bank(7)",
        "P > N / with wire(TB[5], LS7.no): load(R7) / with wire(TB.A, LS1.no): load(R1)"
        " / with wire(TB.A, Or(LS3.no, LS4.no)): load(R2)",
        ["P LS7:13", "LS3:13 LS4:13"],
    ),
    "a row from the rail beside a feed": (
        "A=Bank(4, wires=3)",
        "P > N / feed(TB.A) / with wire(TB.A, Or(LS3.no, LS4.no)): load(R2)",
        ["P LS3:13 LS4:13"],
    ),
    "a row in a block from the bank": (
        _FEW,
        "P > N / feed(TB.A) / TB.A > N / with wire(TB.A, LS1.no): load(R1)"
        " / with wire(TB.A, Or(LS3.no, LS4.no)): load(R2)",
        ["LS3:13 LS4:13"],
    ),
    "terminals with unequal room": (
        "A=Bank(2, wires=4)",
        "P > N / feed(TB[2]) / P > N / with wire(LS1.no, TB.A): load(R1)"
        " / P > N / with wire(LS2.no, TB.A): load(R2)"
        " / P > N / with wire(LS9.no, TB.A, Or(LS3.no, LS4.no)): load(R3)",
        ["LS1:14 R1:A1", "LS2:14 R2:A1", "LS9:14 LS3:13 LS4:13"],
    ),
    "room that only a joined bank has": (
        "A=Bank(2), J=Comb(), B=Bank(2)",
        "TB.A > N / load(R2) / load(R3) / P > N / feed(TB[1])"
        " / P > N / with wire(LS1.no, TB.A): load(R1)",
        ["LS1:14 R1:A1"],
    ),
    "a joined bank that accepts more wires": (
        "A=Bank(4, wires=1), J=Comb(), B=Bank(2, wires=3)",
        "P > N / with wire(LS1.no, TB.A): load(R1)",
        ["LS1:14 R1:A1"],
    ),
    "two rows that go on to one terminal": (
        _FEW,
        "TB.A > N / load(R9) / P > N / with wire(TB.A, TC[1], LS1.no): load(R1)"
        " / with wire(TB.A, TC[1], LS2.no): load(R2)",
        ["P TC:1"],
    ),
    "two rows that go on to one switch": (
        _FEW,
        "TB.A > N / load(R9) / P > N / with wire(TB.A, LS7.no, LS1.no): load(R1)"
        " / with wire(TB.A, LS7.no, LS2.no): load(R2)",
        ["P LS7:13"],
    ),
    "two rows that arrive from one switch and go on to another": (
        _FEW,
        "TB.A > N / load(R9) / P > N / with wire(LS8.no, TB.A, LS7.no, LS1.no): load(R1)"
        " / with wire(LS8.no, TB.A, LS7.no, LS2.no): load(R2)",
        ["LS8:14 LS7:13"],
    ),
    "wires from three terminals of the bank before": (
        "A=Bank(4), B=Bank(2, wires=3)",
        "P > N / feed(TB[4]) / TB[1] > N / feed(TB.B) / TB[2] > N / feed(TB.B)"
        " / TB[3] > N / with wire(TB.B, Or(LS1.no, LS2.no)): load(R1)",
        ["LS1:13 LS2:13"],
    ),
}


def _text(strip: str, rows: str) -> str:
    text = _drawing(strip, _sheets(rows))
    loose = '    TC = Strip("TC", T=Terminals(3, wires=3))\n' if "TC[" in rows else ""
    return text.replace("    TB = Strip(", loose + "    TB = Strip(", 1)


def _wires(built: BuiltProject) -> set[tuple[str, str]]:
    """Return the ends of each wire of *built*, without the jumper bars."""
    return {(str(wire.start), str(wire.end)) for wire in built.wires if wire.kind != "bar"}


@pytest.mark.parametrize("name", ROWS)
def test_the_wires_at_one_name_share_a_terminal(tmp_path: Path, name: str) -> None:
    strip, rows, names = ROWS[name]
    built = again(tmp_path, _text(strip, rows))
    # P feeds some of the banks beside a switch, and two of the drawings use a switch twice.
    assert {finding.code for finding in built.errors} <= {"bypassed", "contact-twice"}
    for each in names:
        pins = set(each.split())
        at = [end for ends in _wires(built) if pins & set(ends) for end in ends if "TB:" in end]
        assert len(at) == len(pins)
        assert len(set(at)) == 1, each
    for style in ("us", "iec"):
        assert faults(built, STYLES[style]) == []


def test_a_random_bank_draws_a_terminal_beside_a_row_once(tmp_path: Path) -> None:
    """The row to LS5 and LS6 uses one terminal, and a feed names TB:3 beside it."""
    built = again(tmp_path, random_banks(489))
    assert faults(built, STYLES["us"]) == []


@pytest.mark.parametrize(
    ("strip", "rows", "lock", "wire", "codes"),
    [
        (
            "A=Bank(4, wires=4), B=Bank(1, wires=2)",
            "TB.B > N / load(R5) / TB[3] > N / with wire(TB.B, Or(LS1.no, LS2.no)): load(R1)",
            {"TB:A": "5", "R5:A1": "5", "LS1:13": "2", "LS2:13": "2"},
            ("TB:3", "TB:B"),
            {"strip-too-small", "lock-stale"},
        ),
        (
            "A=Bank(4), B=Bank(1)",
            "TB[4] > N / with wire(TB.B, LS1.no): load(R1)",
            {"LS1:13": "2"},
            ("TB:4", "TB:5"),
            set(),
        ),
    ],
    ids=["a full bank", "a bank with room"],
)
def test_a_wire_that_joins_two_banks_stays_on_both(
    tmp_path: Path,
    strip: str,
    rows: str,
    lock: dict[str, str],
    wire: tuple[str, str],
    codes: set[str],
) -> None:
    """The lock puts the other wires of the name on TB:2, a terminal of the bank A."""
    entries = "".join(f'"TB:B {end}" = "{number}"\n' for end, number in lock.items())
    (tmp_path / "ferrule.lock").write_text(f"[terminals]\n{entries}", encoding="utf-8")
    built = again(tmp_path, _text(strip, f"P > N / feed(TB.A) / {rows}"))
    assert wire in _wires(built)
    assert ("TB:2", "LS1:13") in _wires(built)
    assert {finding.code for finding in built.findings} - {"volts-missing"} == codes
