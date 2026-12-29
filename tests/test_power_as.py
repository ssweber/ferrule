"""An `as` name on `power()`: one finding for each kind of start, and never a Python error."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_all, caret_text

from ferrule.built import BuiltProject

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *

with Location("Panel"):
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    PE = Rail.earth("PE")
    CB1 = Breaker("CB1", poles=3)
    OL1 = Overload("OL1").spare("trip")
    PS1 = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE)
    TB1 = Strip("TB1", P=Bank(4), T=Terminals(3))
    M1, M2 = Motor("M1").pin(Earth, PE), Motor("M2").pin(Earth, PE)
    PL1, PL2 = PilotLight("PL1"), PilotLight("PL2")
with Sheet("Power"):
    with power(L1, L2, L3), wire(CB1) as FED: load(PS1)
    with power(FED), wire(OL1) as (A1, A2, A3): load(M1)
    with power(PS1.pos): feed(TB1.P)
    with power(L1, L2, L3): feed(TB1[5, 6, 7])
"""

# Each kind of start that power() accepts. Every one is also on the sheet before.
STARTS = {
    "a rail": "L1",
    "three rails": "L1, L2, L3",
    "a bank": "TB1.P",
    "a terminal": "TB1[5]",
    "three terminals": "TB1[5, 6, 7]",
    "a screw": 'OL1["2T1"]',
    "three screws": 'OL1["2T1", "4T2", "6T3"]',
    "poles": "OL1.poles",
    "an as name for one line": "A1",
    "an as name for each line": "A1, A2, A3",
    "an as name for three lines": "FED",
    "a supply output": "PS1.pos",
}
TARGETS = ["U", "(U, V, W)", "(U, V)", "[U, V, W]", "(U, *V)", "(U, (V, W))"]


def row(start: str, target: str = "", end: str = "load(M2)") -> str:
    """Return a drawing whose second sheet has one row from *start*, with *target* after `as`."""
    name = f" as {target}" if target else ""
    return f'{HEAD}with Sheet("Row"):\n    with power({start}){name}: {end}\n'


def said(built: BuiltProject) -> list[tuple[str, int, str]]:
    return [(f.code, f.where.line, f.message) for f in built.findings]


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("start", STARTS.values(), ids=STARTS)
def test_an_as_name_on_power_adds_one_finding(tmp_path: Path, start: str, target: str) -> None:
    _, plain = build_all(tmp_path, row(start))
    path, built = build_all(tmp_path, row(start, target))
    (found,) = [f for f in built.findings if f.code == "power-as"]
    assert (found.where.file, found.where.line) == (str(path), HEAD.count("\n") + 2)
    assert (found.level, caret_text(found)) == ("error", target)
    assert f"remove `as {target}`" in found.hint
    # wire() refuses a star, and names in names.
    names = target if target in ("U", "(U, V, W)", "(U, V)", "[U, V, W]") else "(A, B, C)"
    assert f"with wire(...) as {names}: ..." in found.hint
    # The row connects what it connects without the name.
    built.findings.remove(found)
    assert said(built) == said(plain)
    assert built.wires == plain.wires


USES = {
    "power": "with power(U): load(M2)",
    "power, one of three lines": "with power(U, L2, L3): load(M2)",
    "ret": "with power(PS1.pos, ret=U): load(PL1)",
    "or": "with power(PS1.pos, ret=PS1.neg), wire(Or(U, OL1.trip.no)): load(PL1)",
    "feed": "with power(PS1.pos): feed(U)",
    "a name again": "with power(U) as (X, Y): load(M2)",
    "a wire": "with power(U), wire(OL1.trip.no) as X: ...",
    "pin": 'PL1.pin("X1", U)',
}


@pytest.mark.parametrize("use", USES.values(), ids=USES)
@pytest.mark.parametrize("target", ["U", "(U, V, W)"])
def test_a_row_that_uses_the_name_adds_no_other_error(
    tmp_path: Path, target: str, use: str
) -> None:
    _, built = build_all(tmp_path, f"{row('OL1.poles', target)}    {use}\n")
    errors = [f for f in built.findings if f.level == "error"]
    assert "power-as" in [f.code for f in errors]
    assert not [f for f in errors if f.where.line > HEAD.count("\n") + 2 and f.code != "power-as"]


def test_a_row_from_a_name_that_ferrule_cant_read_is_an_error(tmp_path: Path) -> None:
    rows = 'with Sheet("Row"):\n    with power(PS1.pos, ret=PS1.neg) as U: load(PL1)\n    with power(U): load(PL2)\n'
    _, built = build_all(tmp_path, f"{HEAD}exec({rows!r})\n")
    assert "bad-item" in {f.code for f in built.findings if f.level == "error"}
