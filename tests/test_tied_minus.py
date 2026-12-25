"""A `.pin()` that ties the minus outputs of two supplies by name disagrees with no row.

The tie names a minus screw of the other supply, or the name that `.neg()`
gives it. It places neither output, so rows may start at each supply.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from crossed import cross
from test_resolve import reverse
from texts import printed

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.page import package

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Joins, Pin, Return, Source, Transform
class Supply(Device):
    groundable = True
    inp = Transform("L", Return("N"), default=True)
    pos = Source("+")
    neg = Source("-", minus=True)
    neg2 = Source("-2", minus=True)
    joined = Joins("-", "-2")
class Plain(Supply):
    neg2 = Pin("-2")
MAIN = Location("Main")
with MAIN:
    L, NN = Rail.supply("L", neutral="NN", volts="120vac")
    PE = Rail.earth("PE")
    X1 = Strip("X1", T=Terminals([1, 2, 3, 4, 5, 6, 7, 8, 9]))
    PS1, PS2, PS3, PS4 = [Supply(f"PS{k}") for k in (1, 2, 3, 4)]
    LT1, LT2, LT3, LT4 = [PilotLight(f"LT{k}") for k in (1, 2, 3, 4)]
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("CR1").spare("contact")
"""
ROWS = "".join(
    f'with power(L, ret=NN): load(PS{k})\nwith power(PS{k}["+"], ret=PS{k}["-"]): load(LT{k})\n'
    for k in (1, 2, 3, 4)
)
ROWS += "with power(L, ret=NN), wire(LS1): load(R1)\n"
# Each way to name the minus of supply {k} at the far end of a tie.
NAMES = {"a pin": 'PS{k}["-"]', "a second screw": 'PS{k}["-2"]', "a name": "COM{k}"}
# The supplies that the ties join, as the number of the tied one and of the one that it names.
TIES = {
    "two supplies": [(2, 1)],
    "a chain of three": [(2, 1), (3, 2)],
    "a chain of four": [(2, 1), (3, 2), (4, 3)],
    "two to one": [(2, 1), (3, 1)],
    "one to two": [(3, 1), (3, 2)],
    "a loop of two": [(1, 2), (2, 1)],
    "a loop of three": [(1, 2), (2, 3), (3, 1)],
}
# Whether a row starts at each supply that a tie names, and at each one that has a tie.
STARTS = {"no row": (0, 0), "the named": (1, 0), "the tied": (0, 1), "all": (1, 1)}
SCREWS = {"-": "-", "-2": "-2"}


def drawing(pins: list[str], rows: list[str]) -> str:
    """Return a drawing with the `.pin()`s of *pins* and with *rows* after the common rows."""
    named = {k for k in (1, 2, 3, 4) if any(f"COM{k}" in line for line in [*pins, *rows])}
    lines = [f'COM{k} = PS{k}.neg("COM")' for k in sorted(named)] + pins
    sheet = "".join(f"    {row}\n" for row in [*ROWS.splitlines(), *rows])
    return HEAD + "".join(f"{line}\n" for line in lines) + f'with Sheet("S"):\n{sheet}'


def tied(
    far: str, screw: str, start: str, ties: list[tuple[int, int]], starts: tuple[int, int]
) -> tuple[list[str], list[str]]:
    """Return the `.pin()`s of *ties*, and the rows that *starts* asks for."""
    pins = [f'PS{k}.pin("{screw}", {far.format(k=to)})' for k, to in ties]
    from_named, from_tied = starts
    at = {to for _, to in ties if from_named} | {k for k, _ in ties if from_tied}
    return pins, [f'with power(PS{k}["{start}"]): feed(X1[{k}])' for k in sorted(at)]


def build(tmp_path: Path, text: str, turned: bool = False) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    return ferrule.build(reverse(project) if turned else project)


@pytest.mark.parametrize(
    ("far", "screw", "start", "ties", "starts", "turned"),
    cross(NAMES, SCREWS, SCREWS, TIES, STARTS, {"in order": False, "reversed": True}),
)
def test_a_tie_to_a_minus_that_it_names_disagrees_with_no_row(
    tmp_path: Path,
    far: str,
    screw: str,
    start: str,
    ties: list[tuple[int, int]],
    starts: tuple[int, int],
    turned: bool,
) -> None:
    built = build(tmp_path, drawing(*tied(far, screw, start, ties, starts)), turned)
    assert built.errors == []
    (point,) = [p for p in built.points if "PS1:-" in printed(p.pins)]
    assert {f"PS{k}:-" for pair in ties for k in pair} <= set(printed(point.pins))
    assert "shared-minus" in [f.code for f in built.findings]
    assert [f for f in package(built).findings if f.code == "page-mismatch"] == []


# A place that is no minus output.
LIVE = {
    "a coil behind a contact": 'R1["A1"]',
    "the return of a coil on the 120 V": 'R1["A2"]',
    "a rail": "L",
    "the plus of a supply": 'PS4["+"]',
}


@pytest.mark.parametrize("wrong", [1, 2], ids=["the named one", "the tied one"])
@pytest.mark.parametrize(
    ("far", "live", "screw", "ties", "starts"),
    cross(
        NAMES,
        LIVE,
        SCREWS,
        {name: TIES[name] for name in ("two supplies", "a chain of three", "two to one")},
        {name: STARTS[name] for name in ("the tied", "all")},
    ),
)
def test_a_tie_hides_no_minus_on_a_live_place(
    tmp_path: Path,
    far: str,
    live: str,
    screw: str,
    ties: list[tuple[int, int]],
    starts: tuple[int, int],
    wrong: int,
) -> None:
    pins, rows = tied(far, screw, "-", ties, starts)
    built = build(tmp_path, drawing([*pins, f'PS{wrong}.pin("{screw}", {live})'], rows))
    assert {f.code for f in built.errors} & {"pin-two-points", "two-sources"}


def test_a_tie_disagrees_with_a_second_pin_of_the_same_minus(tmp_path: Path) -> None:
    pins = ['PS2.pin("-", R1["A1"])', 'PS2.pin("-", PS1["-"])']
    built = build(tmp_path, drawing(pins, []))
    assert [f.code for f in built.errors] == ["pin-two-points"]


# Issue 265 keeps these open. Only a tie that names the other minus is known to be a tie.
OPEN = {
    "a terminal": (
        ['PS2.pin("-", X1[5])'],
        ['with power(PS1["-"]): feed(X1[5])', 'with power(PS2["-"]): feed(X1[6])'],
        "PS2:- is already on X1:6",
    ),
    "the return of a load on a terminal": (
        ['PS2.pin("-", LT1["X2"])'],
        ['with power(PS1["-"]): feed(X1[5])', 'with power(PS2["-"]): feed(X1[6])'],
        "PS2:- is already on X1:6",
    ),
}


@pytest.mark.parametrize("name", OPEN)
def test_a_tie_through_another_place_still_disagrees_with_a_row(tmp_path: Path, name: str) -> None:
    pins, rows, message = OPEN[name]
    text = drawing(pins, rows).replace('ret=PS1["-"]', "ret=X1[5]")
    built = build(tmp_path, text)
    assert [f.message for f in built.errors if f.code == "pin-two-points"] == [message]


def test_a_plain_second_screw_on_a_coil_is_an_error_beside_a_tie(tmp_path: Path) -> None:
    """`-2` is a `Pin` and no `Source`, so the coil and the tie put it on two points."""
    pins = ['PS1.pin("-2", R1["A1"])', 'PS2.pin("-", PS1["-"])']
    text = drawing(pins, []).replace("[Supply(", "[Plain(")
    assert [f.code for f in build(tmp_path, text).errors] == ["linked-apart"]
