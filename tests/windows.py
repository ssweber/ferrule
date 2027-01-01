"""Drawings of wires that pass through the window of a sensor, for `test_window.py`.

`PASSED` holds rows. In each, the marks `<<` and `>>` stand around the text
that names a window, so `drawing()` makes the text with the windows, and
`bare()` makes the same drawing without them. A window cuts no wire, so
the two drawings have the same points, wires and lists. No drawing here has
an error or a warning.
"""

from __future__ import annotations

import re

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Input
class Meter(Device):
    current = Input("I1", "I2")
MAIN, FIELD = Location("Main"), Location("Field")
with MAIN:
    L1, L2, L3, N1 = Rail.supply("L1", "L2", "L3", neutral="N1", volts="480y/277vac")
    P, N = Rail.supply("P", neutral="N", volts="24vdc")
    PE = Rail.earth("PE")
"""

# The declaration of each device that a row can name. `drawing()` declares those that it does.
DEVICES = {
    "CB3": 'with MAIN: CB3 = Breaker("CB3", "Pump", poles=3)',
    "CB4": 'with MAIN: CB4 = Breaker("CB4", "Spare feed", poles=3)',
    "CB1": 'with MAIN: CB1 = Breaker("CB1", "Lights", poles=1)',
    "OL1": 'with MAIN: OL1 = Overload("OL1", "Pump").spare("trip")',
    "K1": 'with MAIN: K1 = ControlRelay("CR1", "Run", contacts="NO NO NO")',
    "TB1": 'with MAIN: TB1 = Strip("TB1", G=Terminals(9))',
    "TB2": 'with MAIN: TB2 = Strip("TB2", G=Terminals(3))',
    "TB3": 'with MAIN: TB3 = Strip("TB3", P=Bank(6))',
    "W1": 'W1 = Cable("W1", cores=["BN", "BK", "GY"], ends=(MAIN, FIELD))',
    "M1": 'with FIELD: M1 = Motor("MTR1", "Pump").pin(Earth, PE)',
    "M2": 'with FIELD: M2 = Motor("MTR2", "Fan").pin(Earth, PE)',
    "LT1": 'with MAIN: LT1 = PilotLight("LT1", "Pump on")',
    "LT2": 'with MAIN: LT2 = PilotLight("LT2", "Fan on")',
    "LT3": 'with MAIN: LT3 = PilotLight("LT3", "Pump ready")',
    "LT4": 'with MAIN: LT4 = PilotLight("LT4", "Fan ready")',
    "CB2": 'with MAIN: CB2 = Breaker("CB2", "Fans", poles=1)',
    "PS1": (
        'with MAIN: PS1 = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3)'
        '.pin(Earth, PE)\nD, D0 = PS1.pos("24vdc"), PS1.neg("0vdc")'
    ),
    "FWD": 'with MAIN: FWD = Contactor("M1F", "Forward", aux="NC")',
    "REV": 'with MAIN: REV = Contactor("M1R", "Reverse", aux="NC")',
    "CT1": 'with MAIN: CT1 = CurrentTransformer("CT1", "Pump current"); PM1 = Meter("PM1")',
    "CT2": 'with MAIN: CT2 = GroundFaultTransformer("CT2", "Leakage"); PM2 = Meter("PM2")',
    "CT3": 'with MAIN: CT3 = CurrentTransformer("CT3", "Fan current"); PM3 = Meter("PM3")',
    "CT4": 'with MAIN: CT4 = CurrentTransformer("CT4", "Oven current"); PM4 = Meter("PM4")',
    "CT5": 'with MAIN: CT5 = GroundFaultTransformer("CT5", "Spare relay"); PM5 = Meter("PM5")',
}
# The rows that connect the secondary of each sensor.
SECONDARY = {f"CT{k}": f"with power(CT{k}): sense(PM{k}.current)" for k in range(1, 6)}
COIL = "\nwith power(P, ret=N): load(K1)"

PASSED = {
    "three phases to a motor": "with power(L1, L2, L3), wire(CB3<<, CT2>>): load(M1)",
    "three phases in a header inside another": (
        'with power(L1, L2, L3), wire(CB3("T1,T2,T3")):\n    <<with wire(CT2): >>load(M1)'
    ),
    "a window before the breaker": "with power(L1, L2, L3), wire(<<CT2, >>CB3): load(M1)",
    "a window between two parts": "with power(L1, L2, L3), wire(CB3, <<CT2, >>OL1): load(M1)",
    "a window and nothing else in the header": "with power(L1, L2, L3)<<, wire(CT2)>>: load(M1)",
    "one line": 'with power(P, ret=N), wire(CB1("7")<<, CT1>>): load(LT1)',
    "one line of three": ("with power(L1, L2, L3), wire(CB3<<, (CT1, ..., ...)>>, OL1): load(M1)"),
    "the second line of three": "with power(L1, L2, L3), wire(CB3<<, (..., CT1, ...)>>): load(M1)",
    "one line of three before the breaker": (
        "with power(L1, L2, L3):\n    with wire(<<(CT1, ..., ...), >>CB3): load(M1)"
    ),
    "one line of three from a strip": (
        "with power(L1, L2, L3), wire(CB3): feed(TB1[1, 2, 3])\n"
        "with power(TB1[1, 2, 3])<<, wire((CT1, ..., ...))>>: load(M1)"
    ),
    "one line of three after names": (
        "with power(L1, L2, L3), wire(CB3, OL1) as (A, B, C): ...\n"
        "with power(A, B, C)<<, wire((CT1, ..., ...))>>: load(M1)"
    ),
    "a sensor on each line": (
        "with power(L1, L2, L3), wire(CB3, OL1, <<(CT1, CT3, CT4), >>TB1[1, 2, 3], "
        "(W1.BN, W1.BK, W1.GY)): load(M1)"
    ),
    "one line, and all lines after it": (
        "with power(L1, L2, L3), wire(CB3<<, (..., ..., CT1), CT2>>): load(M1)"
    ),
    "one line of each branch": (
        "with power(L1, L2, L3), wire(Or(<<And((CT1, ..., ...), >>CB3<<)>>, "
        "<<And((..., CT3, ...), >>CB4<<)>>)): load(M1)"
    ),
    "two sensors on one wire": "with power(L1, L2, L3), wire(CB3, <<CT2, CT5, >>OL1): load(M1)",
    "two sensors on two wires": "with power(L1, L2, L3), wire(<<CT5, >>CB3<<, CT2>>): load(M1)",
    "terminals and a cable": (
        "with power(L1, L2, L3), wire(CB3, <<CT2, >>TB1[1, 2, 3], (W1.BN, W1.BK, W1.GY)): load(M1)"
    ),
    "rows of two points through one window": (
        "with power(P, ret=N), wire(CB1<<, CT1>>): load(LT1)\n"
        "with power(P, ret=N), wire(K1.contact[1]<<, CT1>>): load(LT2)" + COIL
    ),
    "a row that ends on a terminal": (
        "with power(P), wire(CB1<<, CT1>>): feed(TB1[1])\nwith power(TB1[1], ret=N): load(LT1)"
    ),
    "a line and its neutral": (
        "with power(L1, N1)<<, wire(CT2)>>: feed((TB1[1], TB1[2]))\n"
        "with power(TB1[1], ret=TB1[2]): load(LT1)"
    ),
    "a branch of an Or": (
        "with power(P, ret=N), wire(Or(And(<<CT1, >>K1.contact[1]), K1.contact[2])): load(LT1)"
        + COIL
    ),
    "after an Or": (
        "with power(P, ret=N), wire(Or(K1.contact[1], K1.contact[2])<<, CT1>>): load(LT1)" + COIL
    ),
    "before an Or": (
        "with power(P, ret=N), wire(<<CT1, >>Or(K1.contact[1], K1.contact[2])): load(LT1)" + COIL
    ),
    "a wire that two loads share": (
        "with power(P, ret=N), wire(CB1<<, CT1>>):\n    load(LT1)\n    load(LT2)"
    ),
    "rows from a bank": (
        "with power(P): feed(TB3.P)\n"
        "with power(TB3.P, ret=N)<<, wire(CT1)>>: load(LT1)\n"
        "with power(TB3.P, ret=N), wire(<<CT1, >>CB1): load(LT2)"
    ),
    "rows from a bank through a window alone": (
        "with power(P): feed(TB3.P)\n"
        "with power(TB3.P, ret=N), wire(<<CT1, >>CB1): load(LT1)\n"
        "with power(TB3.P, ret=N)<<, wire(CT1)>>: load(LT2)"
    ),
    "a bank in the header": "with power(P, ret=N), wire(CB1, <<CT1, >>TB3.P): load(LT1)",
    "branches from a bank": (
        "with power(P): feed(TB3.P)\nwith power(TB3.P, ret=N):\n"
        "    with wire(Or(<<And(CT1, >>K1.contact[1]<<)>>, <<And(CT1, >>K1.contact[2]<<)>>)):"
        " load(LT1)" + COIL
    ),
    "a bank and an Or": (
        "with power(P, ret=N), wire(CB1, TB3.P, Or(<<And(CT1, >>K1.contact[1]<<)>>, "
        "<<And(CT1, >>K1.contact[2]<<)>>)): load(LT1)" + COIL
    ),
    "a branch that starts at a bank": (
        "with power(P, ret=N), wire(Or(K1.contact[1], And(TB3.P, <<CT1, >>K1.contact[2]))):"
        " load(LT1)" + COIL
    ),
    "a bank and three rows": (
        "with power(P, ret=N), wire(TB3.P):\n    with wire(<<CT1, >>K1.contact[1]): load(LT1)\n"
        "    with wire(<<CT1, >>K1.contact[2]): load(LT2)\n"
        "    with wire(<<CT1, >>K1.contact[3]): load(K1)"
    ),
    "a bank and a row through a window": (
        "with power(P, ret=N), wire(TB3.P):\n    with wire(<<CT1, >>K1.contact[1]): load(LT1)\n"
        "    with wire(TB3.P, K1.contact[2]): load(LT2)" + COIL
    ),
    "a row that goes on from a load": (
        'with power(P, ret=N): load(LT1)\nwith power(LT1["X1"], ret=N)<<, wire(CT1)>>: load(LT2)'
    ),
    "one sensor on each of two branches": (
        "with power(P, ret=N), wire(Or(And(<<CT1, >>K1.contact[1]), And(<<CT2, >>K1.contact[2]))):"
        " load(LT1)" + COIL
    ),
    "a window over rows of a body": (
        "with power(P, ret=N)<<, wire(CT1)>>:\n    with wire(CB1): load(LT1)\n"
        "    with wire(K1.contact[1]): load(LT2)" + COIL
    ),
    "a ground wire": (
        'with power(L1, L2, L3), wire(CB3): load(M1)\nwith power(PE)<<, wire(CT1)>>: feed(M1["PE"])'
    ),
    "a wire with a name": (
        "with power(P, ret=N), wire(<<CT1, >>CB1) as lamps: load(LT1)\n"
        "with power(lamps, ret=N): load(LT2)"
    ),
    "an And with a sensor alone": "with power(P, ret=N), wire(CB1<<, And(CT1)>>): load(LT1)",
    "an And with two sensors alone": (
        "with power(L1, L2, L3), wire(<<And(CT2, (CT1, ..., ...)), >>CB3): load(M1)"
    ),
    "an And of sensors in a branch": (
        "with power(P, ret=N), wire(Or(And(<<And(CT1), >>CB1), K1.contact[1])): load(LT1)" + COIL
    ),
    "a sensor before and after a part": (
        "with power(L1, L2, L3), wire(<<CT2, >>CB3<<, CT2>>): load(M1)"
    ),
    "a neutral as the second line": (
        "with power(P, N)<<, wire((..., CT1))>>: feed(TB1[1, 2])\n"
        "with power(TB1[1], ret=TB1[2]): load(LT1)"
    ),
    "a window before a contact and a branch from a bank": (
        "with power(P, ret=N), wire(<<CT1, >>Or(K1.contact[1], And(TB3.P, K1.contact[2]))):"
        " load(LT1)" + COIL
    ),
    "two contactors that meet at an overload": (
        "with power(L1, L2, L3), wire(CB3) as (A, B, C):\n"
        "    with wire(FWD<<, CT2>>): feed(OL1.poles)\n"
        "with power(C, B, A):\n    with wire(REV<<, CT2>>): feed(OL1.poles)\n"
        "with power(OL1.poles): load(M1)\n"
        "with power(P, ret=N):\n"
        "    with wire(REV.aux.nc): load(FWD)\n    with wire(FWD.aux.nc): load(REV)"
    ),
    # A chain() or the jumpers of a bank move the wires of these. The current through the window is
    # the same.
    "three loads in a chain": (
        "with power(P, ret=N), wire(CB1<<, CT1>>), chain():\n    load(LT1)\n    load(LT2)\n    load(LT3)"
    ),
    "three contacts in a chain": (
        "with power(P, ret=N), wire(CB1<<, CT1>>), chain(), wire("
        "Or(K1.contact[1], K1.contact[2], K1.contact[3])): load(LT1)" + COIL
    ),
    "a wire of its own beside a chain": (
        "with power(P), wire(CB1) as lamps: pass\n"
        'with power(CB1["2"], ret=N)<<, wire(CT1)>>: load(LT1)\n'
        "with power(lamps, ret=N), chain():\n    load(LT2)\n    load(LT3)\n    load(LT4)"
    ),
    "two loads from a bank": (
        "with power(P): feed(TB3.P)\nwith power(TB3.P, ret=N):\n"
        "    <<with wire(CT1): >>load(LT1)\n    <<with wire(CT1): >>load(LT2)"
    ),
}


def _text(rows: str, sensors: list[str]) -> str:
    """Return the drawing of *rows*, with *sensors* and every other device that a row names."""
    names = [
        n for n in DEVICES if n in sensors or n not in SECONDARY and re.search(rf"\b{n}\b", rows)
    ]
    body = "\n".join([rows, *(SECONDARY[n] for n in sensors)])
    indented = "".join(f"    {row}\n" for row in body.splitlines())
    return HEAD + "".join(f"{DEVICES[n]}\n" for n in names) + f'with Sheet("S"):\n{indented}'


def sensors_of(rows: str) -> list[str]:
    """Return the sensors whose windows *rows* name."""
    return [n for n in SECONDARY if re.search(rf"\b{n}\b", rows)]


def drawing(rows: str) -> str:
    """Return the drawing of *rows*, with each window that they name."""
    return _text(re.sub(r"<<(.*?)>>", r"\1", rows), sensors_of(rows))


def bare(rows: str) -> str:
    """Return the drawing of *rows* with no window. It declares and wires the same sensors."""
    return _text(re.sub(r"<<.*?>>", "", rows), sensors_of(rows))


WINDOWS = {name: drawing(rows) for name, rows in PASSED.items()}
