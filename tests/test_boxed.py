"""Test the figures and the arrows of the devices that are wired and that no row draws.

`ferrule.grid.boxed` gives each such device a figure with its wired pins.
The line of the row that a pin is wired to ends at an arrow such as "R3-A1".
The figure of each device that no `show=` lists is on the sheet "Devices".
"""

from __future__ import annotations

from dataclasses import replace
from itertools import permutations
from pathlib import Path

import page_checks
import pytest
from crossed import cross
from test_build import build_all, build_text
from test_shapes import PLC1_PINS, spare
from texts import without_ratings
from ways import WAYS

from ferrule.grid.page import Package, package
from ferrule.grid.screws import dashed
from ferrule.ids import PinId, tag_of
from ferrule.style import PAPERS, Style

HEAD = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    LS1, R1 = LimitSwitch("LS1"), ControlRelay("R1").spare("contact")
"""
ROWS = """with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1.no) as X: load(R1)
"""
TWO = """    LS2, R2 = LimitSwitch("LS2"), ControlRelay("R2").spare("contact")
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1.no) as X: load(R1)
with Sheet("T"%s):
    with power(P, ret=N):
        with wire(LS2.no) as Y: load(R2)
"""
R3 = 'R3 = ControlRelay("R3", "Run signal").spare("contact")'
LT1 = 'LT1 = PilotLight("LT1", "Power on")'
METER = """from ferrule.device import Device
from ferrule.parts import Input
class Meter(Device):
    current = Input("I1", "I2")
P, N"""
BANK = f'{HEAD}    {LT1}\n    TB = Strip("TB", C=Bank(2), J=Comb(), D=Bank(2))\n' + ROWS.replace(
    "wire(LS1.no)", "wire(LS1.no, %s)"
)

THREE = HEAD.replace(
    "P, N =",
    'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")\nPE = Rail.earth("PE")\nP, N =',
)
DRIVE = 'VFD1 = Drive("VFD1").pin(Earth, PE)'
FED = f'{DRIVE}.pin("R/L1", L1).pin("S/L2", L2).pin("T/L3", L3)'
# Two sensors plug into one field box, and they share the leads BN and BU of its cable.
BOX = """from ferrule import *
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Pin
class Prox(Sensor, connector=M12_4): ...
class Box2(FieldBox, connector=M12_4):
    BN, BU, WH, GN = (Pin(c, wires=1) for c in ("BN", "BU", "WH", "GN"))
    port1 = Attach("BN", "BU", "WH", kind="connector", numbers=["1", "3", "4"])
    port2 = Attach("BN", "BU", "GN", kind="connector", numbers=["1", "3", "4"])
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    FU1, LS1, LS2 = Fuse("FU1", amps=1), LimitSwitch("LS1"), LimitSwitch("LS2")
    R1, R2 = (ControlRelay(tag).spare("contact") for tag in ("R1", "R2"))
with Location("Field"):
    PX1, PX2 = Prox("PX1"), Prox("PX2")
    BOX1 = Box2("BOX1").mount(port1=PX1, port2=PX2)
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1.no) as X: load(R1)
        with wire(LS2.no) as Y: load(R2)
    with power(P), wire(FU1) as F: ...
PX1.pin("BN", F).pin("BU", N).pin("BK", X)
PX2.pin("BN", F).pin("BU", N).pin("BK", Y)
"""
GROUNDED = """from ferrule import *
from ferrule.hardware.generic import *
L1, N = Rail.supply("L1", neutral="N", volts="120vac")
PE = Rail.earth("PE")
with Location("Main"):
    LS1, R1 = LimitSwitch("LS1"), ControlRelay("R1").spare("contact")
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE).pin("-", PE)
with Sheet("S"):
    with power(L1, ret=N): load(PS1)
    with power(PS1["+"], ret=PS1["-"]):
        with wire(LS1.no): load(R1)
"""

# Each case is a drawing, the arrows of each sheet that it writes, and the texts of each figure. The
# texts are each pin with what it goes to, then the tag, then the description.
CASES: dict[str, tuple[str, list[list[str]], list[str]]] = {
    "issue 196": (
        f"{HEAD}    {R3}\n{ROWS}" + 'R3.pin("A1", X).pin("A2", N)\n',
        [["R3-A1"]],
        ["A1 LS1-14 / 1 A2 N R3 Run signal"],
    ),
    "a lamp on two rails": (
        f"{HEAD}    {LT1}\n{TWO % ''}" + 'LT1.pin("X1", P).pin("X2", N)\n',
        [[], []],
        ["X1 P X2 N LT1 Power on"],
    ),
    "two devices on one sheet": (
        f"{HEAD}    {R3}\n    {LT1}\n{ROWS}"
        'R3.pin("A1", X).pin("A2", N)\nLT1.pin("X1", X).pin("X2", N)\n',
        [["LT1-X1", "R3-A1"]],
        ["A1 LS1-14 / 1 A2 N R3 Run signal", "X1 LS1-14 / 1 X2 N LT1 Power on"],
    ),
    "a device wired to rows of two sheets": (
        f"{HEAD}    {R3}\n{TWO % ''}" + 'R3.pin("A1", X).pin("A2", Y)\n',
        [["R3-A1"], ["R3-A2"]],
        ["A1 LS1-14 / 1 A2 LS2-14 / 2 R3 Run signal"],
    ),
    "a device that show= moves": (
        f"{HEAD}    {R3}\n    {LT1}\n{TWO % ', show=[R3]'}"
        'R3.pin("A1", X).pin("A2", N)\nLT1.pin("X1", X).pin("X2", N)\n',
        [["LT1-X1", "R3-A1"], []],
        ["A1 LS1-14 / 1 A2 N R3 Run signal", "X1 LS1-14 / 1 X2 N LT1 Power on"],
    ),
    "a device wired to another one that no row draws": (
        f"{HEAD}    {R3}\n    {LT1}\n{TWO % ''}"
        'R3.pin("A1", X).pin("A2", N)\nLT1.pin("X1", R3["A1"]).pin("X2", N)\n',
        [["R3-A1"], []],
        ["A1 LS1-14, LT1-X1 / 1 A2 N R3 Run signal", "X1 R3-A1 / 1 X2 N LT1 Power on"],
    ),
    "a pin inside a row": (
        f"{HEAD}    {LT1}\n"
        '    LS2, TB = LimitSwitch("LS2"), Strip("TB", T=Terminals(2, wires=4))\n'
        'with Sheet("S"):\n    with power(P, ret=N):\n'
        '        with wire(LS1.no, TB[2], LS2.no): load(R1)\nLT1.pin("X1", TB[2]).pin("X2", N)\n',
        [["LT1-X1"]],
        ["X1 TB-2 / 1 X2 N LT1 Power on"],
    ),
    # LT1 is on the terminal at the end of the line, and R3 on the contact before the terminal.
    "a pin in an Or before a terminal": (
        f"{HEAD}    {R3}\n    {LT1}\n"
        '    LS2, TB = LimitSwitch("LS2"), Strip("TB", T=Terminals(2, wires=4))\n'
        'with Sheet("S"):\n    with power(P, ret=N):\n'
        "        with wire(Or(LS1.no, LS2.no), TB[1]) as X: load(R1)\n"
        'LT1.pin("X1", X).pin("X2", N)\nR3.pin("A1", LS1["14"]).pin("A2", N)\n',
        [["LT1-X1", "R3-A1"]],
        ["A1 LS1-14 / 1 A2 N R3 Run signal", "X1 TB-1 / 1 X2 N LT1 Power on"],
    ),
    "a lamp on the pins of a coil": (
        f"{HEAD}    {LT1}\n{ROWS}" + 'LT1.pin("X1", R1["A1"]).pin("X2", R1["A2"])\n',
        [["LT1-X1"]],
        ["X1 R1-A1 / 1 X2 R1-A2 / N LT1 Power on"],
    ),
    # A block of the other sheet starts from X, so the row has an arrow for X too.
    "a lamp on a terminal behind an arrow": (
        f"{HEAD}    {LT1}\n"
        '    R2, TB = ControlRelay("R2").spare("contact"), Strip("TB", T=Terminals(2, wires=4))\n'
        'with Sheet("S"):\n    with power(P, ret=N):\n'
        "        with wire(LS1.no, TB[2]) as X: load(R1)\n"
        'with Sheet("T"):\n    with power(X, ret=N): load(R2)\n'
        'LT1.pin("X1", TB[2]).pin("X2", N)\n',
        [["LT1-X1", "X"], ["X"]],
        ["X1 TB-2 / 1 X2 N LT1 Power on"],
    ),
    # The row uses TB:1, and the wire to LT1 leaves TB:2.
    "a lamp on the name of a row that ends at a bank": (
        BANK % "TB.C" + 'LT1.pin("X1", X).pin("X2", N)\n',
        [["LT1-X1"]],
        ["X1 TB-2 / 1 X2 N LT1 Power on"],
    ),
    "a lamp on a bank": (
        BANK % "TB.C" + 'LT1.pin("X1", TB.C).pin("X2", N)\n',
        [["LT1-X1"]],
        ["X1 TB-2 / 1 X2 N LT1 Power on"],
    ),
    "a lamp on a bank behind a comb": (
        BANK % "TB.C" + 'LT1.pin("X1", TB.D).pin("X2", N)\n',
        [["LT1-X1"]],
        ["X1 TB-3 / 1 X2 N LT1 Power on"],
    ),
    # The arrow stands after the row in the row, because that row names R1.
    "a lamp on a coil behind a terminal": (
        f"{HEAD}    {LT1}\n"
        '    TB = Strip("TB", T=Terminals(2, wires=4))\n'
        'with Sheet("S"):\n    with power(P, ret=N):\n'
        "        with wire(LS1.no):\n            with wire(TB[1]): load(R1)\n"
        'LT1.pin("X1", R1["A1"]).pin("X2", N)\n',
        [["LT1-X1"]],
        ["X1 R1-A1 / 1 X2 N LT1 Power on"],
    ),
    # A row feeds the terminal, and a block with a branch starts at it.
    "a lamp on a terminal between two blocks": (
        f"{HEAD}    {LT1}\n"
        '    LS2, LS3 = LimitSwitch("LS2"), LimitSwitch("LS3")\n'
        '    TB = Strip("TB", T=Terminals(2, wires=4))\n'
        'with Sheet("S"):\n    with power(P):\n        with wire(LS1.no): feed(TB[1])\n'
        "    with power(TB[1], ret=N):\n        with wire(Or(LS2.no, LS3.no)): load(R1)\n"
        'LT1.pin("X1", TB[1]).pin("X2", N)\n',
        [["LT1-X1"]],
        ["X1 TB-1 / 1 X2 N LT1 Power on"],
    ),
    "a lamp on a current transformer": (
        HEAD.replace("P, N", METER, 1) + f"    {LT1}\n"
        '    CT1, PM1 = CurrentTransformer("CT1"), Meter("PM1")\n'
        'with Sheet("S"):\n    with power(P, ret=N), wire(CT1, LS1.no): load(R1)\n'
        "    with power(CT1): sense(PM1.current)\n"
        'LT1.pin("X1", CT1["X2"]).pin("X2", N)\n',
        [["LT1-X1"]],
        ["X1 CT1-X2 / 3 X2 N LT1 Power on"],
    ),
    # The rows start at the outputs of T1, VFD1 and PS1, and no row draws the devices themselves.
    "a lamp on a transformer that only pins feed": (
        f'{THREE}    {LT1}\n    R3 = ControlRelay("R3").spare("contact")\n'
        '    T1 = Transformer("T1", primary="480vac", secondary="120vac")'
        f'.pin("H1", L1).pin("H2", L2)\n{ROWS}'
        '    with power(T1["X1"], ret=T1["X2"]): load(R3)\n'
        'LT1.pin("X1", T1["X1"]).pin("X2", T1["X2"])\n',
        [[]],
        ["H1 L1 H2 L2 X1 LT1-X1 / 2 X2 LT1-X2 / 3 T1", "X1 T1-X1 / 2 X2 T1-X2 / 3 LT1 Power on"],
    ),
    "a lamp on a drive that only pins feed": (
        f'{THREE}    {LT1}\n    {FED}\nwith Location("Field"): M1 = Motor("M1").pin(Earth, PE)\n'
        f'{ROWS}    with power(VFD1["U/T1"], VFD1["V/T2"], VFD1["W/T3"]): load(M1)\n'
        'LT1.pin("X1", VFD1["U/T1"]).pin("X2", VFD1["V/T2"])\n',
        [[]],
        [
            "R/L1 L1 S/L2 L2 T/L3 L3 PE U/T1 LT1-X1 / 2 V/T2 LT1-X2 / 3 W/T3 4 VFD1",
            "X1 VFD1-U/T1 / 2 X2 VFD1-V/T2 / 3 LT1 Power on",
        ],
    ),
    "a lamp on a supply that only pins feed": (
        f'{THREE}    {LT1}\n    R3 = ControlRelay("R3").spare("contact")\n'
        '    PS1 = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc")'
        f'.pin("L", L1).pin("N", L2).pin(Earth, PE)\n{ROWS}'
        '    with power(PS1["+"], ret=PS1["-"]): load(R3)\n'
        'LT1.pin("X1", PS1["+"]).pin("X2", PS1["-"])\n',
        [[]],
        ["L L1 N L2 + LT1-X1 / 2 - LT1-X2 / 3 PE PS1", "X1 PS1-+ / 2 X2 PS1-- / 3 LT1 Power on"],
    ),
    # A row draws VFD1, and no row names its outputs.
    "a motor on the pins of a drive in a row": (
        f'{THREE}    {DRIVE}\nwith Location("Field"): M1 = Motor("M1").pin(Earth, PE)\n'
        f"{ROWS}    with power(L1, L2, L3): load(VFD1)\n"
        'M1.pin("T1", VFD1["U/T1"]).pin("T2", VFD1["V/T2"]).pin("T3", VFD1["W/T3"])\n',
        [[]],
        [
            "R/L1 L1 S/L2 L2 T/L3 L3 PE U/T1 M1-T1 / 2 V/T2 M1-T2 / 3 W/T3 M1-T3 / 4 VFD1",
            "T1 VFD1-U/T1 / 2 T2 VFD1-V/T2 / 3 T3 VFD1-W/T3 / 4 PE M1",
        ],
    ),
    "a contact block on a pushbutton": (
        HEAD.replace("import *\nP", "import *\nfrom ferrule.hardware.automationdirect import *\nP")
        + f'    PB1 = Pushbutton("PB1").mount([ECX1040()])\n{ROWS}PB1.pin("13", P).pin("14", X)\n',
        [["PB1-14"]],
        ["13 P 14 LS1-14 / 1 PB1"],
    ),
    "a relay in a socket with a spare contact": (
        f'{HEAD}    R3 = ControlRelay("R3").mount(RelaySocket()).spare("contact")\n{ROWS}'
        'R3.pin("A1", X).pin("A2", N)\n',
        [["R3-A1"]],
        ["A1 LS1-14 / 1 A2 N R3"],
    ),
    "a sensor on a cordset": (
        HEAD
        + '    PX1 = Sensor("PX1", connector=M12_4).mount(Cordset(connector=M12_4))\n'
        + ROWS
        + 'PX1.pin("BN", P).pin("BU", N).pin("BK", X)\n',
        [["PX1-BK"]],
        ["BN P BU N BK LS1-14 / 1 PX1"],
    ),
    "a transformer with a primary on a row": (
        """from ferrule import *
from ferrule.hardware.generic import *
L1, L2 = Rail.supply("L1", "L2", volts="480vac")
with Location("Main"):
    CB1 = Breaker("CB1", poles=2, amps=5)
    LS1, R1 = LimitSwitch("LS1"), ControlRelay("R1").spare("contact")
    T1 = Transformer("T1", primary="480vac", secondary="120vac")
with Sheet("Power"):
    with power(L1, L2), wire(CB1) as (A, B): ...
T1.pin("H1", A).pin("H2", B)
with Sheet("Control"):
    with power(T1["X1"], ret=T1["X2"]):
        with wire(LS1.no): load(R1)
""",
        [["T1-H1", "T1-H2"], []],
        ["H1 CB1-2 / 4 H2 CB1-4 / 5 X1 1 X2 3 T1"],
    ),
    "a supply with a pin on a row": (
        """from ferrule import *
from ferrule.hardware.generic import *
L1, N = Rail.supply("L1", neutral="N", volts="120vac")
PE = Rail.earth("PE")
with Location("Main"):
    LS1, FU1 = LimitSwitch("LS1"), Fuse("FU1", amps=2)
    R1 = ControlRelay("R1").spare("contact")
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin("N", N).pin(Earth, PE)
P24, N24 = PS1.pos("24vdc"), PS1.neg("0vdc")
with Sheet("Power"):
    with power(L1), wire(FU1) as F1: ...
with Sheet("Control"):
    with power(P24, ret=N24):
        with wire(LS1.no): load(R1)
PS1.pin("L", F1)
""",
        [["PS1-L"], []],
        ["L FU1-2 / 2 N N + 24vdc - 0vdc PE PS1"],
    ),
    # The ground of X2 is on the earth rail, and X2 keeps its own name.
    "a grounded transformer on a row": (
        """from ferrule import *
from ferrule.hardware.generic import *
L1, L2 = Rail.supply("L1", "L2", volts="480vac")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=2, amps=5)
    R1 = ControlRelay("R1").spare("contact")
    T1 = Transformer("T1", primary="480vac", secondary="120vac").pin("X2", PE)
HOT, NEU = T1.x1("120-H"), T1.x2("120-N")
with Sheet("S"):
    with power(L1, L2), wire(CB1) as (A, B): ...
    with power(HOT, ret=NEU): load(R1)
T1.pin("H1", A).pin("H2", B)
""",
        [["T1-H1", "T1-H2"]],
        ["H1 CB1-2 / 1 H2 CB1-4 / 2 X1 120-H X2 PE T1"],
    ),
    "a lamp on a grounded transformer": (
        f'{THREE}    {LT1}\n    R3 = ControlRelay("R3").spare("contact")\n'
        '    T1 = Transformer("T1", primary="480vac", secondary="120vac")'
        f'.pin("H1", L1).pin("H2", L2).pin("X2", PE)\n{ROWS}'
        '    with power(T1["X1"], ret=T1["X2"]): load(R3)\n'
        'LT1.pin("X1", T1["X1"]).pin("X2", T1["X2"])\n',
        [[]],
        [
            "H1 L1 H2 L2 X1 LT1-X1 / 2 X2 PE, LT1-X2 / 3 T1",
            "X1 T1-X1 / 2 X2 T1-X2 / 3 LT1 Power on",
        ],
    ),
    "a motor on a drive, with its earth on the drive": (
        f'{THREE}    {DRIVE}\nwith Location("Field"): M1 = Motor("M1").pin(Earth, VFD1.earth)\n'
        f"{ROWS}    with power(L1, L2, L3): load(VFD1)\n"
        'M1.pin("T1", VFD1["U/T1"]).pin("T2", VFD1["V/T2"]).pin("T3", VFD1["W/T3"])\n',
        [[]],
        [
            "R/L1 L1 S/L2 L2 T/L3 L3 PE U/T1 M1-T1 / 2 V/T2 M1-T2 / 3 W/T3 M1-T3 / 4 VFD1",
            "T1 VFD1-U/T1 / 2 T2 VFD1-V/T2 / 3 T3 VFD1-W/T3 / 4 PE VFD1-PE / PE M1",
        ],
    ),
    # The rail is on both sides of the terminal, and no page draws R2 as a figure.
    "a lamp on a coil behind a terminal on a rail": (
        f'{HEAD}    {LT1}\n    R2 = ControlRelay("R2").spare("contact")\n'
        '    TB = Strip("TB", T=Terminals(2, wires=4))\n'
        f"{ROWS}        with wire(TB[1]): load(R2)\n"
        'LT1.pin("X1", R2["A1"]).pin("X2", N)\n',
        [[]],
        ["X1 R2-A1 / P X2 N LT1 Power on"],
    ),
    # Issue 229: the build has one wire for each shared lead, and the box of PX2 left it out.
    "two sensors that share the leads of a field box": (
        BOX,
        [["PX1-BK", "PX1-BN", "PX2-BK", "PX2-BN"]],
        ["BN FU1-2 / 3 BU N BK LS1-14 / 1 PX1", "BN FU1-2 / 3 BU N BK LS2-14 / 2 PX2"],
    ),
    # The row draws the wire to the lead BN at PX1, so the box of PX2 gives only its number.
    "a sensor that shares a lead with one in a row": (
        BOX.replace("        with wire(LS1.no) as X: load(R1)\n", "")
        .replace(
            "wire(FU1) as F: ...",
            "wire(FU1, LS1.no) as F: ...\n    with power(F, ret=N), wire(PX1): load(R1)",
        )
        .replace('PX1.pin("BN", F).pin("BU", N).pin("BK", X)\n', ""),
        [["PX2-BK"]],
        ["BN 3 BU N BK LS2-14 / 1 PX2"],
    ),
    # Issue 229: a row draws PS1, and neither a page nor a finding had the wire from PE to PS1:-.
    "a grounded supply in a row": (GROUNDED, [[]], ["L L1 N N + 1 - PE PE PS1"]),
    # Issue 229: both marks looked the same.
    "devices on two earth rails": (
        THREE.replace("P, N =", 'IE = Rail.earth("IE")\nP, N =')
        + f'    {FED}.spare("U/T1", "V/T2", "W/T3")\n'
        + 'with Location("Field"): M1 = Motor("M1").pin(Earth, IE)\n'
        + ROWS.replace('"S"', '"S", show=[VFD1]')
        + 'M1.pin("T1", L1).pin("T2", L2).pin("T3", L3)\n',
        [[]],
        [
            "R/L1 L1 S/L2 L2 T/L3 L3 PE PE U/T1 spare V/T2 spare W/T3 spare VFD1",
            "T1 L1 T2 L2 T3 L3 PE IE M1",
        ],
    ),
    "a motor whose earth goes to a drive": (
        """from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
with Location("Main"):
    VFD1 = Drive("VFD1").pin("R/L1", L1).pin("S/L2", L2).pin("T/L3", L3).pin(Earth, PE)
with Location("Field"): M1 = Motor("M1").pin(Earth, VFD1.earth)
OUT = VFD1.output("T1,T2,T3")
with Sheet("S"):
    with power(OUT): load(M1)
""",
        [[]],
        ["R/L1 L1 S/L2 L2 T/L3 L3 PE M1-PE / PE U/T1 T1 V/T2 T2 W/T3 T3 VFD1"],
    ),
}


def _drawn(tmp_path: Path, text: str, style: Style) -> Package:
    """Return the pages of *text*, which has no error and no fault on its pages."""
    built = build_text(tmp_path, text, "panel.py")[1]
    assert built.errors == []
    found = package(built, style)
    assert [each.concise() for each in without_ratings(found.findings)] == []
    assert page_checks.package_faults(built, found, style) == []
    return found


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize("case", CASES.values(), ids=CASES)
def test_a_wired_device_that_no_row_draws_has_a_box(
    tmp_path: Path, case: tuple[str, list[list[str]], list[str]], style: Style
) -> None:
    """Issue 196: R3 was in the wire list, and no page had it. Issue 647: it is on a page of its own."""
    text, arrows, figures = case
    found = _drawn(tmp_path, text, style)
    glyphs = [page.placed.grid.glyphs for page in found.pages]
    assert [sorted(g.text for g in each if g.kind == "arrow") for each in glyphs] == [*arrows, []]
    assert found.pages[-1].title == "Devices"
    assert figures == sorted(
        " ".join(each.text for each in figure.texts)
        for page in found.pages
        for figure in page.figures
    )
    shown = {"a device that show= moves": "R3", "devices on two earth rails": "VFD1"}
    on = {f.device: page.title for page in found.pages for f in page.figures}
    away = {tag for tag, title in on.items() if title != "Devices"}
    assert away == {shown[name] for name in shown if CASES[name] is case}


@pytest.mark.parametrize("fed", [False, True], ids=["by pins", "by a row"])
@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_the_earth_stub_of_a_motor_names_the_pin_of_the_drive(
    tmp_path: Path, style: Style, fed: bool
) -> None:
    """Issue 458: no page drew the wire from VFD1:PE to M1:PE."""
    text, _, _ = CASES["a motor whose earth goes to a drive"]
    if fed:
        text = text.replace('.pin("R/L1", L1).pin("S/L2", L2).pin("T/L3", L3)', "").replace(
            'with Sheet("S"):\n', 'with Sheet("S"):\n    with power(L1, L2, L3): load(VFD1)\n'
        )
    page = _drawn(tmp_path, text, style).pages[0]
    assert "VFD1-PE" in {each.text for each in page.placed.entries}


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_a_box_on_the_devices_page_moves_no_row(tmp_path: Path, style: Style) -> None:
    (bare,) = _drawn(tmp_path, HEAD + ROWS, style).pages
    text = f'{HEAD}    {LT1}\n{ROWS}LT1.pin("X1", P).pin("X2", N)\n'
    (rows, _) = _drawn(tmp_path, text, style).pages
    assert [g.box for g in rows.placed.glyphs] == [g.box for g in bare.placed.glyphs]


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_an_arrow_hangs_on_the_line_that_feeds_the_loads(tmp_path: Path, style: Style) -> None:
    """A block after the row would draw a second line across, beside the first one."""
    text = f"{HEAD}    {R3}\n    {LT1}\n{ROWS}            load(LT1)\n" + (
        'R3.pin("A1", X).pin("A2", N)\n'
    )
    text = text.replace(" as X: load(R1)", " as X:\n            load(R1)")
    page = _drawn(tmp_path, text, style).pages[0]
    grid = page.placed.grid
    after = min(g.column for g in grid.glyphs if g.device == "LS1")
    loads = min(g.column for g in grid.glyphs if g.device in ("R1", "LT1"))
    across = {c for (_, c), cell in grid.cells.items() if after < c < loads and "S" in cell.sides}
    assert len(across) == 1


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_a_wire_from_a_ziplink_module_ends_at_an_arrow(tmp_path: Path, style: Style) -> None:
    """The row names the pin of the PLC, and the wire leaves the terminal of the module."""
    text = f"""from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N", volts="24vdc")
PE = Rail.earth("PE")
with Location("Main"):
    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE).pin("C1", N).pin("C0", N)
    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])
{spare("PLC1", PLC1_PINS, "V1 Y1 C1 C0")}    R1 = ControlRelay("R1").spare("contact")
    LT1 = PilotLight("LT1")
with Sheet("S"):
    with power(P, ret=N):
        with wire(PLC1.y[1]) as X: load(R1)
LT1.pin("X1", X).pin("X2", N)
"""
    page, devices = _drawn(tmp_path, text, style).pages
    assert [g.text for g in page.placed.grid.glyphs if g.kind == "arrow"] == ["LT1-X1"]
    figure, _ = devices.figures
    assert "ZL1-Y1 / 1" in {each.text for each in figure.texts}


@pytest.mark.parametrize("at", ["X", "TB[1]"], ids=["at a device", "at a terminal"])
def test_a_wire_with_no_arrow_is_an_info(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at: str
) -> None:
    """The check works out the arrows from the wires, and not from the arrows that `boxed()` adds."""
    text = BANK % "TB[1]" if at != "X" else f"{HEAD}    {LT1}\n{ROWS}"
    text += f'LT1.pin("X1", {at}).pin("X2", N)\n'
    built = build_text(tmp_path, text, "panel.py")[1]
    monkeypatch.setattr("ferrule.grid.boxed._rows", lambda *_: [])
    (info,) = without_ratings(package(built).findings)
    assert info.code == "wire-not-drawn"
    assert info.problem.endswith(f"the wire from {'LS1:14' if at == 'X' else 'TB:1'} to LT1:X1")


@pytest.mark.parametrize(
    ("case", "rows", "style"), cross(CASES, {"rows": True, "no rows": False}, WAYS)
)
def test_each_wire_of_a_box_is_drawn_or_has_its_info(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: tuple[str, list[list[str]], list[str]],
    rows: bool,
    style: Style,
) -> None:
    """With no rows to find, `boxed()` adds no arrow, and each wire that needs one has the info."""
    built = build_text(tmp_path, case[0], "panel.py")[1]
    if not rows:
        monkeypatch.setattr("ferrule.grid.boxed._rows", lambda *_: [])
    found = package(built, style)
    assert "page-mismatch" not in {each.code for each in found.findings}
    infos = " ".join(each.problem for each in found.findings if each.code == "wire-not-drawn")
    arrows = {glyph.text for page in found.pages for glyph in page.placed.grid.glyphs}
    figures = {
        each.device: " ".join(text.text for text in each.texts)
        for page in found.pages
        for each in page.figures
    }
    # An earth mark has no text. The figure at the other end names the pin.
    marks = {
        PinId(each.device, terminal.pin)
        for page in found.pages
        for each in page.figures
        for terminal in each.terminals
        if terminal.earth
    }
    points = {point.id: point for point in built.points}
    assert figures
    for wire in built.wires:
        point = points[wire.point] if wire.point is not None else None
        # A row draws a wire of its own.
        if wire.sheet is not None or point is None:
            continue
        for pin, far in permutations(wire.drawn or (wire.start, wire.end)):
            if not isinstance(pin, PinId) or pin.tag not in figures:
                continue
            by_figure = bool(point.rails) or tag_of(far) in figures
            text = str(point.name) if tag_of(far) is None else dashed(far)
            if pin in marks:
                continue
            drawn = text in figures[pin.tag] and (by_figure or dashed(pin) in arrows)
            assert drawn != (f"from {wire.start} to {wire.end}" in infos), wire.id


def test_the_arrows_stand_in_the_order_of_the_pins(tmp_path: Path) -> None:
    text = (
        f'{THREE}    CB1 = Breaker("CB1", poles=3)\n    {DRIVE}.spare("U/T1", "V/T2", "W/T3")\n'
        + ROWS.replace('"S"', '"S", show=[VFD1]')
        + "    with power(L1, L2, L3), wire(CB1) as (A, B, C): ...\n"
        'VFD1.pin("R/L1", A).pin("S/L2", B).pin("T/L3", C)\n'
    )
    (page,) = _drawn(tmp_path, text, WAYS["us"]).pages
    arrows = [glyph for glyph in page.placed.grid.glyphs if glyph.kind == "arrow"]
    arrows.sort(key=lambda glyph: glyph.track)
    assert [glyph.text for glyph in arrows] == ["VFD1-R/L1", "VFD1-S/L2", "VFD1-T/L3"]


def test_the_boxes_stand_in_the_order_of_the_tags(tmp_path: Path) -> None:
    lamps = "".join(f'    PilotLight("LT{i}").pin("X1", P).pin("X2", N)\n' for i in (10, 2, 11, 1))
    built = build_text(tmp_path, HEAD + lamps + ROWS, "panel.py")[1]
    page = package(built).pages[-1]
    assert [figure.device for figure in page.figures] == ["LT1", "LT2", "LT10", "LT11"]


@pytest.mark.parametrize(
    "tag",
    ["PB1", "R1", "R3"],
    ids=["a mounted contact in a row", "a coil in a row", "every pin spare"],
)
def test_show_with_a_device_that_has_no_figure_is_a_warning(tmp_path: Path, tag: str) -> None:
    text = """from ferrule import *
from ferrule.hardware.automationdirect import ECX1040
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    PB1 = Pushbutton("PB1").mount([ECX1040()])
    R1, R3 = ControlRelay("R1").spare("contact"), ControlRelay("R3").spare()
with Sheet("S", show=[%s]):
    with power(P, ret=N):
        with wire(PB1): load(R1)
"""
    built = build_text(tmp_path, text % tag, "panel.py")[1]
    assert built.errors == []
    (found,) = without_ratings(package(built).findings)
    (frame,) = found.frames
    assert (found.code, found.level, frame.where.line) == ("show-item", "warning", 8)
    assert (frame.label, frame.token) == (f"this sheet has no figure of {tag}", tag)
    assert (frame.where.col, frame.where.length) == (23, len(tag))


@pytest.mark.parametrize("listed", [False, True], ids=["on no sheet", "in show="])
def test_a_card_that_no_row_names_has_its_figure(tmp_path: Path, listed: bool) -> None:
    """The row has an arrow to the figure, on the Devices page or on its own sheet."""
    text = (
        HEAD.replace("generic import *", "automationdirect import RS4N_DE", 1).replace(
            "\nP, N", "\nfrom ferrule.hardware.generic import *\nP, N", 1
        )
        + '    K1 = RS4N_DE("K1-4").pin("5", P).spare("coil[2..4]", "ch[1..4]")\n'
        + (ROWS.replace('"S"', '"S", show=[K1]') if listed else ROWS)
        + 'K1.pin("1", X)\n'
    )
    built = build_text(tmp_path, text, "panel.py")[1]
    assert built.errors == []
    pages = package(built).pages
    boxes = [(page.title, [figure.device for figure in page.figures]) for page in pages]
    assert boxes == ([("S", ["K1-4"])] if listed else [("S", []), ("Devices", ["K1-4"])])
    assert [g.text for g in pages[0].placed.grid.glyphs if g.kind == "arrow"] == ["K1-4-1"]
    assert page_checks.package_faults(built, package(built)) == []


def test_a_device_in_a_row_outside_a_sheet_is_not_unused_too(tmp_path: Path) -> None:
    text = f"{TWO % ''}".split("with Sheet(")[0]
    last = "with power(P, ret=N):\n    with wire(LS2.no): load(R2)\n"
    _, built = build_all(tmp_path, HEAD + text + ROWS + last)
    codes = [f.code for f in built.findings if f.level == "error"]
    assert "row-outside-sheet" in codes
    assert "device-unused" not in codes


MODULES = "".join(
    f'    M{n} = RS4N_DE("RM{n}", relays="R{n}1..R{n}4").pin("1..4", N, jumpered=True).spare("5..16")\n'
    for n in (1, 2, 3, 4)
)
CROWDED = f"""from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import *
P, N = Rail.supply("P", "N", volts="24vdc")
PE = Rail.earth("PE")
with Location("Main"):
    PLC1 = C0_10DD2E_D("PLC1").pin({{("C1", "C2", "C0", "0V"): N, ("V1", "V2", "24vdc"): P, Earth: PE}})
    PLC1.spare("X4", "X5", "X6", "X7", "X8", "Y4", "Y5", "Y6", "ETH")
{MODULES}    LS1, LS2 = LimitSwitch("LS1", "Some door is closed 1"), LimitSwitch("LS2", "Some door is closed 2")
    LS3, LS4 = LimitSwitch("LS3", "Some door is closed 3"), LimitSwitch("LS4", "Some door is closed 4")
    LS5, LS6 = LimitSwitch("LS5", "Some door is closed 5"), LimitSwitch("LS6", "Some door is closed 6")
    R1, R2 = ControlRelay("R1").spare("contact"), ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
with Sheet("In"%s):
    with power(P):
        with wire(LS1.no): sense(PLC1.x[1])
        with wire(LS2.no): sense(PLC1.x[2])
        with wire(LS4.no, LS5.no, LS6.no): sense(PLC1.x[3])
    with power(P, ret=N):
        with wire(PLC1.y[1]): load(R1)
        with wire(PLC1.y[2]): load(R2)
        with wire(PLC1.y[3], LS3.no): load(R3)
"""


@pytest.mark.parametrize(("way", "code"), [("us", "row-too-wide"), ("iec", "row-not-drawn")])
def test_a_row_with_no_room_beside_a_box_names_the_move_of_the_box(
    tmp_path: Path, way: str, code: str
) -> None:
    style = replace(WAYS[way], sheet_size=PAPERS["letter"], sheet_layout="portrait")
    shown = ", show=[PLC1, M1, M2, M3, M4]"
    move = "list the device in the `show=` of another sheet"

    def errors(text: str) -> list[tuple[str, bool]]:
        found = package(build_text(tmp_path, text)[1], style).findings
        return [(f.code, move in str(f.hint)) for f in found if f.level == "error"]

    said = errors(CROWDED % shown)
    assert (code, True) in said
    assert all(named for _, named in said)
    # The advice works.
    assert errors(CROWDED % "" + f'with Sheet("PLC"{shown}): ...\n') == []


def test_a_box_too_tall_for_the_devices_sheet_points_at_its_device(tmp_path: Path) -> None:
    pins = ", ".join(f'"{n}"' for n in range(1, 61))
    text = HEAD.replace(
        "P, N",
        f"""from ferrule.device import Device
from ferrule.parts import Pin
class Tall(Device):
    drawn_as = "block"
    terminals = ({pins})
    {"; ".join(f'p{n} = Pin("{n}")' for n in range(1, 61))}
P, N""",
        1,
    )
    text += '    T1 = Tall("T1").spare("1..60")\n' + ROWS
    _, built = build_text(tmp_path, text)
    line = next(i for i, each in enumerate(text.splitlines(), 1) if "T1 = Tall" in each)
    (said,) = [f for f in package(built).findings if f.code == "page-crowded"]
    assert said.where.line == line
    assert "too tall" in said.problem
