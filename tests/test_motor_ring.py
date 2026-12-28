"""The text in the ring of a motor: "3~", "1~", or only "M" when its symbol states no phases."""

from __future__ import annotations

from pathlib import Path

import pytest
from ways import WAYS, directed

import ferrule
from ferrule import symbols
from ferrule.built import BuiltProject
from ferrule.flow import LEVEL, UPRIGHT, Flow
from ferrule.grid.page import package
from ferrule.scene import Circle, Text
from ferrule.style import STYLE, Style

HEAD = """
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load, Through

class TwoLead(Device):
    windings = Load("1", "2", symbol="motor_1ph")

class TwoSpeed(Device):
    windings = Load("HI", "LO", "COM", symbol="motor_1ph")

class SixLead(Device):
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor_3ph")

class SixLeadMotor(Motor):
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor_3ph")

class Fan(Motor, phases=1):
    part = "FAN-1"

class ThreeParts(Device):
    u = Load("U1", "U2", symbol="motor")
    v = Load("V1", "V2", symbol="motor")
    w = Load("W1", "W2", symbol="motor")

class StartsAndEnds(Device):
    starts = Load("U1", "V1", "W1", symbol="motor_3ph")
    ends = Load("W2", "U2", "V2", symbol="motor_3ph")

class Plain(Device):
    windings = Load("1", "2", symbol="motor")

PE = Rail.earth("PE")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
A, B, C = Rail.supply("A", "B", "C")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    K1 = Contactor("K1").spare("coil")
    K2 = Contactor("K2").spare("coil")
    VFD1 = Drive("VFD1").pin(Earth, PE)
    CR1 = ControlRelay("CR1").spare("coil")
    CR2 = ControlRelay("CR2").spare("coil")
"""

THREE = 'M = Motor("M1").pin(Earth, PE)'
SPEEDS = (
    "with power(L1):\n    with wire(CR1) as hi: ...\nwith power({low}):\n"
    '    with wire(CR2) as lo: ...\nM.pin({{"HI": hi, "LO": lo, "COM": L2}})'
)
SIX = (
    "with power(L1, L2, L3):\n    with wire(K1) as (u, v, w): ...\n"
    'M.pin({"U1": u, "V1": v, "W1": w, "U2": v, "V2": w, "W2": u})'
)

# The declaration of the motor, its rows, and the symbol of each motor part. The rows change nothing.
CASES = {
    "three lines": (THREE, "with power(L1, L2, L3), wire(K1): load(M)", "motor_3ph"),
    "a drive with no voltage": (THREE, "with power(VFD1.output): load(M)", "motor_3ph"),
    "three lines with no voltage": (THREE, "with power(A, B, C): load(M)", "motor_3ph"),
    "a reversing pair": (
        THREE,
        "with power(L1, L2, L3), wire(K1): load(M)\nwith power(L3, L2, L1), wire(K2): load(M)",
        "motor_3ph",
    ),
    "a lead that DC can reach too": (
        THREE,
        "with power(L1, L2, L3), wire(K1): load(M)\nwith power(P, L2, L3), wire(K2): load(M)",
        "motor_3ph",
    ),
    "no line": (THREE, "with power(L1, L2, L3): load(VFD1)", "motor_3ph"),
    "six leads on three lines": ('M = SixLead("M1")', SIX, "motor_3ph"),
    "six leads in a subclass of Motor": (
        'M = SixLeadMotor("M1").pin(Earth, PE)',
        SIX,
        "motor_3ph",
    ),
    "a single-phase motor on two lines": (
        'M = Motor("M1", phases=1).pin(Earth, PE)',
        "with power(L1, L2): load(M)",
        "motor_1ph",
    ),
    "a single-phase motor on a line and a return": (
        'M = Motor("M1", phases=1).pin(Earth, PE)',
        "with power(L1, ret=L2): load(M)",
        "motor_1ph",
    ),
    "a part class of a single-phase motor": (
        'M = Fan("M1").pin(Earth, PE)',
        "with power(L1, L2): load(M)",
        "motor_1ph",
    ),
    "two lines": ('M = TwoLead("M1")', "with power(L1, L2): load(M)", "motor_1ph"),
    "two lines with no voltage": ('M = TwoLead("M1")', "with power(A, B): load(M)", "motor_1ph"),
    "two speeds on one line": ('M = TwoSpeed("M1")', SPEEDS.format(low="L1"), "motor_1ph"),
    "two speeds on two lines": ('M = TwoSpeed("M1")', SPEEDS.format(low="L3"), "motor_1ph"),
    "a DC motor": ('M = Plain("M1")', "with power(P, N): load(M)", "motor"),
    "a type that states no phases": ('M = Plain("M1")', "with power(L1, L2): load(M)", "motor"),
    "three windings as three parts": (
        'M = ThreeParts("M1")',
        'M.pin({"U1": L1, "U2": L2, "V1": L2, "V2": L3, "W1": L3, "W2": L1})',
        "motor",
    ),
    "the starts and the ends of the windings as two parts": (
        'M = StartsAndEnds("M1")',
        "with power(L1, L2, L3), wire(K1): load(M.starts)\n"
        "with power(L1, L2, L3), wire(K2): load(M.ends)",
        "motor_3ph",
    ),
}
WORDS = {"motor_3ph": ["M", "3~"], "motor_1ph": ["M", "1~"], "motor": ["M"]}


def build(tmp_path: Path, device: str, rows: str) -> BuiltProject:
    lines = [HEAD.rstrip(), 'with Location("Field"):', f"    {device}", 'with Sheet("S"):']
    path = tmp_path / "panel.py"
    path.write_text("\n".join([*lines, *(f"    {x}" for x in rows.splitlines())]), encoding="utf-8")
    return ferrule.build(ferrule.record(path))


@pytest.mark.parametrize(("device", "rows", "symbol"), CASES.values(), ids=CASES)
def test_the_symbol_of_a_motor_is_the_one_that_its_type_states(
    tmp_path: Path, device: str, rows: str, symbol: str
) -> None:
    built = build(tmp_path, device, rows)
    (motor,) = [d for d in built.devices if d.tag == "M1"]
    # No case uses each part of the panel. ferrule must take every row as written.
    assert {f.code for f in built.errors} <= {"unconnected-pin", "device-unused"}
    loads = [part.symbol for part in motor.parts if part.role == "Load"]
    assert {*loads} == {symbol}


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize("case", ["three lines", "two lines", "a DC motor"])
def test_the_page_prints_the_phases_in_the_ring(tmp_path: Path, case: str, style: Style) -> None:
    device, rows, symbol = CASES[case]
    placed = package(build(tmp_path, device, rows), style).pages[0].placed
    (index,) = [i for i, g in enumerate(placed.grid.glyphs) if g.device == "M1"]
    assert [s.text for s in placed.glyphs[index].shapes if isinstance(s, Text)] == WORDS[symbol]


@pytest.mark.parametrize("flow", [LEVEL, UPRIGHT], ids=["level", "upright"])
@pytest.mark.parametrize("lines", [1, 2, 3, 6])
@pytest.mark.parametrize(("name", "words"), [("motor_1ph", "1~"), ("motor_3ph", "3~")])
def test_the_phases_stand_under_the_m_in_the_ring_of_a_plain_motor(
    name: str, words: str, lines: int, flow: Flow
) -> None:
    style = directed(STYLE, flow)
    sym, plain = (symbols.symbol(each, lines, style=style) for each in (name, "motor"))
    top, under = [s for s in sym.shapes if isinstance(s, Text)]
    (ring,) = [s for s in sym.shapes if isinstance(s, Circle)]
    assert (top.text, under.text) == ("M", words)
    assert (top.x, under.x) == (pytest.approx(ring.cx), pytest.approx(ring.cx))
    size = style.types.mark.size
    assert size <= under.y - top.y < 1.5 * size
    # The two texts stand as far over the middle of the ring as under it.
    assert (top.y + under.y) / 2 - size / 3 == pytest.approx(ring.cy)
    assert (sym.box, sym.pins) == (plain.box, plain.pins)
    assert set(sym.shapes) - {top, under} < set(plain.shapes)
