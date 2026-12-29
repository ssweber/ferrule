"""Two outputs of one supply on earth are a short, and one output of each supply is a bond.

The short is an error for each type of supply, whether its `takes` states a
voltage between the outputs or not, and for each way to write the two
grounds.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from crossed import cross
from test_build import build_text, codes
from test_resolve import reverse
from texts import printed

import ferrule
from ferrule.findings import Finding
from ferrule.grid.page import package

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Joins, Pin, Source, Transform
class Supply(Device):
    groundable = True
    inp = Transform("L", "N", default=True)
class Plain(Supply):
    pos = Source("+")
    neg = Source("-", minus=True)
class Ends(Supply):
    a, b = Source("X1"), Source("X2")
class Screws(Plain):
    pos2 = Source("+2")
    neg2 = Pin("-2")
    plus, minus = Joins("+", "+2"), Joins("-", "-2")
class Windings(Ends):
    takes = {"first": ("volts", "a", "b"), "second": ("volts", "c", "d")}
    first: str | None = None
    second: str | None = None
    c, d = Source("Y1"), Source("Y2")
MAIN = Location("Main")
with MAIN:
    L, NN = Rail.supply("L", neutral="NN", volts="120vac")
    PE = Rail.earth("PE")
    X1 = Strip("X1", G=Terminals([1, 2, 3]))
    LT1 = PilotLight("LT1")
"""
POWER = 'PowerSupply("{}", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)'
# The declaration of each supply and the two outputs that go to earth.
SHORTED = {
    "a PowerSupply": (POWER, "+", "-"),
    "a Transformer": ('Transformer("{}", primary="120vac", secondary="24vac")', "X1", "X2"),
    "no takes": ('Plain("{}")', "+", "-"),
    "a joined - screw": ('Screws("{}")', "+", "-2"),
    "both joined screws": ('Screws("{}")', "+2", "-2"),
    "one winding of two": ('Windings("{}")', "Y1", "Y2"),
}
# The .pin() and the row that put an output on earth, on a terminal of its own.
WAYS = {
    "a .pin()": ('{s}.pin("{p}", PE)', ""),
    "a row": ("", 'with power({s}["{p}"]): feed(PE)'),
    "a row through a terminal": ("", 'with power({s}["{p}"]), wire(X1[{n}]): feed(PE)'),
}


def drawing(supplies: dict[str, str], grounds: list[tuple[str, str, str]]) -> str:
    """Return a drawing of *supplies*, with the *grounds*: a supply, its output and a way."""
    pins, rows = [], [f"with power(L, ret=NN): load({s})" for s in supplies]
    for n, (s, p, way) in enumerate(grounds, 1):
        pin, row = WAYS[way]
        pins.append(pin.format(s=s, p=p, n=n))
        rows.append(row.format(s=s, p=p, n=n))
    made = "".join(f"    {s} = {text.format(s)}\n" for s, text in supplies.items())
    sheet = "".join(f"    {row}\n" for row in rows if row)
    return HEAD + made + "".join(f"{pin}\n" for pin in pins if pin) + f'with Sheet("S"):\n{sheet}'


def shorts(tmp_path: Path, text: str, turned: bool = False) -> list[Finding]:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    built = ferrule.build(reverse(project) if turned else project)
    return [f for f in built.findings if f.code == "two-sources"]


@pytest.mark.parametrize(
    ("supply", "one", "other", "turned"),
    cross(
        SHORTED,
        {way: way for way in WAYS},
        {way: way for way in WAYS},
        {"in order": False, "reversed": True},
    ),
)
def test_two_outputs_of_one_supply_on_earth_are_a_short(
    tmp_path: Path, supply: tuple[str, str, str], one: str, other: str, turned: bool
) -> None:
    made, a, b = supply
    text = drawing({"PS1": made}, [("PS1", a, one), ("PS1", b, other)])
    (found,) = shorts(tmp_path, text, turned)
    assert found.level == "error"
    assert found.hint == "ground only one of them, and remove the other connection to earth"
    assert found.message.endswith(" through PE")


# The supplies and the output of each that goes to earth, with no short.
APART = {
    "two supplies": ({"PS1": POWER, "PS2": POWER}, [("PS1", "+"), ("PS2", "-")]),
    "two supplies with no takes": (
        {"PS1": 'Plain("{}")', "PS2": 'Plain("{}")'},
        [("PS1", "+"), ("PS2", "-")],
    ),
    "two windings": ({"PS1": 'Windings("{}")'}, [("PS1", "X1"), ("PS1", "Y2")]),
    # The secondary of a current transformer that no meter uses has to be shorted.
    "a shorted current transformer": (
        {"CT1": 'CurrentTransformer("{}", ratio="50:5")'},
        [("CT1", "X1"), ("CT1", "X2")],
    ),
    "two screws of one output": ({"PS1": 'Screws("{}")'}, [("PS1", "-"), ("PS1", "-2")]),
}


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", APART)
def test_outputs_with_no_voltage_between_them_may_both_go_to_earth(
    tmp_path: Path, name: str, way: str
) -> None:
    supplies, outputs = APART[name]
    assert shorts(tmp_path, drawing(supplies, [(s, p, way) for s, p in outputs])) == []


# The wrong place that the .pin() of a 0 V names, and the row that feeds the place through LS1.
LIVE = {
    "a coil": ('R1["A1"]', "with power(L, ret=NN), wire(LS1.no): load(R1)"),
    "a terminal": (
        "X1[2]",
        "with power(L), wire(LS1.no): feed(X1[2])\nwith power(X1[2], ret=NN): load(R1)",
    ),
}


@pytest.mark.parametrize("name", LIVE)
def test_a_0_v_pinned_to_a_live_circuit_is_an_error_when_a_row_starts_there(
    tmp_path: Path, name: str
) -> None:
    """The 120 V goes to earth through the 0 V when LS1 closes."""
    place, fed = LIVE[name]
    devices = (
        f'    PS1 = {POWER.format("PS1")}\n    LS1 = LimitSwitch("LS1")\n'
        f'    R1 = ControlRelay("CR1").spare("contact")\nPS1.pin("-", {place})\n'
    )
    rows = (
        f"with power(L, ret=NN): load(PS1)\n{fed}\nwith power(NN): feed(PE)\n"
        'with power(PS1["-"]), wire(X1[1]): feed(PE)\nwith power(PS1["+"], ret=X1[1]): load(LT1)'
    )
    sheet = "".join(f"    {row}\n" for row in rows.splitlines())
    _, built = build_text(tmp_path, f'{HEAD}{devices}with Sheet("S"):\n{sheet}', "panel.py")
    assert "pin-two-points" in dict(codes(built))


def two_supplies(ties: str, start: str, supply: str = POWER) -> str:
    """Return a drawing of PS1, a *supply*, and PS2, with the *ties* and the rows of *start*.

    LT1 is on PS1 and LT2 on PS2, and LS1 switches the relay R1 on the 120 V.
    """
    made = "".join(f"    {s} = {t.format(s)}\n" for s, t in (("PS1", supply), ("PS2", POWER)))
    fed = "with power(L, ret=NN)" if supply == POWER else "with power(L, NN)"
    rows = f"""\
{fed}: load(PS1)
with power(L, ret=NN): load(PS2)
with power(L, ret=NN), wire(LS1.no): load(R1)
with power(PS1["+"], ret=PS1["-"]): load(LT1)
{start}
with power(PS2["+"], ret=X1[1]): load(LT2)"""
    sheet = "".join(f"    {row}\n" for row in rows.splitlines())
    devices = (
        f'{made}    LT2, LS1 = PilotLight("LT2"), LimitSwitch("LS1")\n'
        '    R1 = ControlRelay("CR1").spare("contact")\n'
    )
    return f'{HEAD}{devices}{ties}\nwith Sheet("S"):\n{sheet}'


# The tie of the two minus outputs, the row that starts at a minus, and the type of PS1.
TIED = {
    "a row from the tied minus": ('PS2.pin("-", PS1["-"])', 'with power(PS2["-"]): feed(X1[1])'),
    "a row from the other minus": ('PS2.pin("-", PS1["-"])', 'with power(PS1["-"]): feed(X1[1])'),
    "a row from each": (
        'PS2.pin("-", PS1["-"])',
        'with power(PS1["-"]): feed(X1[2])\nwith power(PS2["-"]): feed(X1[1])',
    ),
    "a name of the other minus": (
        'COM = PS1.neg("COM")\nPS2.pin("-", COM)',
        'with power(PS2["-"]): feed(X1[1])',
    ),
    "a name of the tied minus": (
        'COM = PS2.neg("COM")\nPS2.pin("-", PS1["-"])',
        "with power(COM): feed(X1[1])",
    ),
}


@pytest.mark.parametrize("back", ['PS1["-"]', "X1[1]"])
@pytest.mark.parametrize("name", TIED)
def test_a_row_may_start_at_a_minus_that_is_tied_to_another(
    tmp_path: Path, name: str, back: str
) -> None:
    """The two minus outputs are one point, and no page misses the wire between them."""
    text = two_supplies(*TIED[name]).replace('ret=PS1["-"]', f"ret={back}")
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.errors == []
    assert "shared-minus" in dict(codes(built))
    tied = [p for p in built.points if {"PS1:-", "PS2:-", "X1:1"} <= set(printed(p.pins))]
    assert len(tied) == 1
    assert [f for f in package(built).findings if f.code == "page-mismatch"] == []


# The ties, with one to the coil of R1, and the pin that the error is about.
LIVE_TIES = {
    "the tied minus": ('PS2.pin("-", R1["A1"])\nPS2.pin("-", PS1["-"])', "PS2:-"),
    "the other minus": ('PS1.pin("-", R1["A1"])\nPS2.pin("-", PS1["-"])', "PS2:-"),
}


@pytest.mark.parametrize("name", LIVE_TIES)
def test_a_tied_minus_that_is_pinned_to_a_live_circuit_is_an_error(
    tmp_path: Path, name: str
) -> None:
    ties, pin = LIVE_TIES[name]
    start = 'with power(PS2["-"]), wire(X1[1]): feed(PE)'
    _, built = build_text(tmp_path, two_supplies(ties, start), "panel.py")
    said = [f.message for f in built.errors if f.code == "pin-two-points"]
    assert said and all(message.startswith(pin) for message in said)


@pytest.mark.parametrize(
    ("pinned", "start", "code"),
    [("-", "-", "pin-two-points"), ("-", "-2", "pin-two-points"), ("-2", "-", "linked-apart")],
)
def test_a_joined_minus_screw_pinned_to_a_live_circuit_is_an_error(
    tmp_path: Path, pinned: str, start: str, code: str
) -> None:
    """Issue 265 has the case that is left: a `.pin()` on `-2` with a row from `-2` is an info."""
    row = f'with power(PS1["{start}"]), wire(X1[1]): feed(PE)'
    ties = f'PS1.pin("{pinned}", R1["A1"])\nPS2.pin("-", X1[1])'
    text = two_supplies(ties, row, SHORTED["a joined - screw"][0])
    _, built = build_text(tmp_path, text, "panel.py")
    assert code in [f.code for f in built.errors]


@pytest.mark.parametrize(("pinned", "start"), [("-", "-"), ("-", "-2"), ("-2", "-")])
def test_a_row_may_start_at_a_joined_minus_screw_of_a_grounded_supply(
    tmp_path: Path, pinned: str, start: str
) -> None:
    """Issue 265 has the case that is left: a row from the -2 that is itself on PE."""
    ties = f'PS1.pin("{pinned}", PE)\nPS2.pin("-", X1[1])'
    row = f'with power(PS1["{start}"]): feed(X1[1])'
    text = two_supplies(ties, row, SHORTED["a joined - screw"][0])
    _, built = build_text(tmp_path, text, "panel.py")
    assert (built.errors, "earth-bond" in dict(codes(built))) == ([], True)
