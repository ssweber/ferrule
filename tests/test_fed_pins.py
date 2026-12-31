"""Test a row into a pin that a `.pin()` feeds, such as V1 of a PLC output.

The row can add no wire there (`ONE`), or share the wire of the
`.pin()` (`KEPT`). In every other case the pin has more than one wire and one
`pin-fed-twice` warning (`TWICE`).
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import replace
from pathlib import Path

import pytest
from ways import STYLES

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.compose import grids
from ferrule.grid.mismatch import mismatches
from ferrule.grid.page import package

HEAD = """\
from ferrule import *
from ferrule.device import Each
from ferrule.hardware.automationdirect import C0_10DD2E_D, RS4N_DE
from ferrule.hardware.generic import *
from ferrule.parts import Through

class Sinks(PlcModule):
    terminals = ("C", "Y1")
    y = Each()
    def define(self):
        return super().define() | {"y[1]": Through("C", "Y1", symbol="plc_output")}

class SinksTo(PlcModule):
    terminals = ("C", "Y1")
    y = Each()
    def define(self):
        return super().define() | {"y[1]": Through("Y1", "C", symbol="plc_output")}

P, M = Rail.supply("P", neutral="M", volts="24vdc")
PE = Rail.earth("PE")
MAIN, FIELD = Location("Panel"), Location("Field")
with MAIN:
    TB1 = Strip("TB1", P=Bank(4), M=Bank(4))
    TB2 = Strip("TB2", P=Bank(4), T=Terminals([7, 8]))
    R1, R2, R3 = (ControlRelay(f"R{n}").spare("contact") for n in (1, 2, 3))
"""
FEED = """\
with Sheet("Feed"):
    with power(P): feed(TB1.P)
"""
FEED_M = 'with Sheet("Feed"):\n    with power(M): feed(TB1.M)\n'
FEED_TB2 = "    with power(P): feed(TB2.P)\n"
ROWS = 'with Sheet("Rows"):\n    with power(P, ret=M):\n'
AT_TB1 = ROWS.replace("power(P,", "power(TB1.P,")
AT_TB2 = 'with Sheet("More"):\n    with power(TB2.P, ret=M):\n'
PLC = """\
with MAIN: PLC1 = C0_10DD2E_D("PLC1").pin({{{}, "24vdc": P, ("0V", "C0", "C1", "C2"): M, Earth: PE}})
PLC1.spare("X1..X8", "Y3..Y5", "ETH")
"""
PLC_TB1 = PLC.format('("V1", "V2"): TB1.P')
Y1 = "        with wire(PLC1.y[1]): load(R1)\n"
Y2 = "        with wire(PLC1.y[2]): load(R2)\n"
Y6 = "        with wire(PLC1.y[6]): load(R2)\n"
K1 = 'with MAIN: K1 = ControlRelay("K1"){}\n'
K2 = 'with MAIN: K2 = ControlRelay("K2").pin("13", K1["13"])\n'
K3 = 'with MAIN: K3 = ControlRelay("K3").pin("13", K2["13"])\n'
ON_TB1, ON_K1 = '.pin("13", TB1.P)', '.pin("13", K1["13"])'
ROW1 = "        with wire(K1.contact): load(R1)\n"
ROW2 = "        with wire(K2.contact): load(R2)\n"
ROW3 = "        with wire(K3.contact): load(R3)\n"
COIL1, COIL2, COIL3 = (f"        load(K{n})\n" for n in (1, 2, 3))
RING = 'K1.pin("13", K2["13"])\n'
AT_K1 = '    with power(K1["13"], ret=M):\n'
BREAKER = 'with MAIN: CB1 = Breaker("CB1", poles=1)\n'
CONTACTORS = """\
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
with MAIN:
    CB1 = Breaker("CB1", poles=3)
    MT1, MT2 = Motor("MT1").pin(Earth, PE), Motor("MT2").pin(Earth, PE)
    C1 = Contactor("C1")
    C2 = Contactor("C2").pin({"1L1": C1["1L1"], "3L2": C1["3L2"], "5L3": C1["5L3"]})
with Sheet("Motors"):
    with power(L1, L2, L3):
        with wire(CB1):
            with wire(C1): load(MT1)
            with wire(C2): load(MT2)
    with power(P, ret=M):
        load(C1)
        load(C2)
"""
SUPPLIES = """\
AC1, AC2 = Rail.supply("AC1", neutral="AC2", volts="120vac")
with MAIN:
    TB3 = Strip("TB3", L=Bank(2))
    PS1, PS2 = (PowerSupply(f"PS{n}").pin(Earth, PE).spare("+", "-") for n in (1, 2))
with Sheet("Feed"):
    with power(AC1): feed(TB3.L)
"""

ONE = {
    "an output": (PLC_TB1 + FEED + ROWS + Y1, ["PLC1:V1"], ["TB1:1 > PLC1:V1"]),
    "an output, drawn before the feed of the strip": (
        PLC_TB1 + ROWS + Y1 + FEED,
        ["PLC1:V1"],
        ["TB1:1 > PLC1:V1"],
    ),
    "two outputs on one common, on two sheets": (
        PLC_TB1 + FEED + ROWS + Y1 + ROWS.replace("Rows", "More") + Y2,
        ["PLC1:V1"],
        ["TB1:1 > PLC1:V1"],
    ),
    "an output in an Or": (
        PLC_TB1
        + 'with MAIN: LS1 = LimitSwitch("LS1")\n'
        + FEED
        + ROWS
        + "        with wire(Or(PLC1.y[1], LS1.no)): load(R1)\n",
        ["PLC1:V1"],
        ["TB1:1 > PLC1:V1"],
    ),
    "the common of an output that sinks": (
        'with MAIN: CD = Sinks("CD").pin("C", TB1.M)\n'
        + FEED_M
        + 'with Sheet("Rows"):\n    with power(M):\n        with wire(CD.y[1]) as X: ...\n'
        + "    with power(P, ret=X): load(R1)\n",
        ["CD:C"],
        ["TB1:5 > CD:C"],
    ),
    "a base with supplied jumpers": (
        'with MAIN: R5 = RS4N_DE("R5").pin("13..16", TB1.P, jumpered=True)\n'
        + 'R5.spare("7", "3", "8", "4", "11", "12")\n'
        + FEED
        + ROWS
        + "        with wire(R5.ch[1]): load(R1)\n        with wire(R5.ch[2]): load(R2)\n"
        + "        load(R5.coil[1])\n        load(R5.coil[2])\n",
        ["R5:13", "R5:14"],
        ["TB1:1 > R5:13"],
    ),
    "a row from the name of a supply output": (
        'AC1, AC2 = Rail.supply("AC1", neutral="AC2", volts="120vac")\n'
        + 'with MAIN: PS1 = PowerSupply("PS1").pin(Earth, PE)\n'
        + K1.format('.pin("13", TB2.P)')
        + 'with Sheet("Supply"):\n    with power(AC1, ret=AC2): load(PS1)\n'
        + '    with power(PS1.pos("V24"), ret=PS1.neg("V0")):\n'
        + "        feed(TB2.P)\n"
        + ROW1
        + COIL1,
        ["K1:13"],
        ["TB2:1 > K1:13"],
    ),
    "a contact jumpered from one that a strip feeds, and rows from the rail": (
        K1.format(ON_TB1) + K2 + FEED + ROWS + ROW1 + ROW2 + COIL1 + COIL2,
        ["K1:13", "K2:13"],
        ["K1:13 > K2:13", "TB1:1 > K1:13"],
    ),
    "contacts jumpered from one that the bank feeds": (
        K1.format(ON_TB1) + K2 + K3 + FEED + AT_TB1 + ROW1 + ROW2 + ROW3 + COIL1 + COIL2 + COIL3,
        ["K1:13", "K2:13", "K3:13"],
        ["K1:13 > K2:13", "K2:13 > K3:13", "TB1:1 > K1:13"],
    ),
    "contacts jumpered from one that a row from the bank feeds": (
        K1.format("") + K2 + K3 + FEED + AT_TB1 + ROW1 + ROW2 + ROW3 + COIL1 + COIL2 + COIL3,
        ["K1:13", "K2:13", "K3:13"],
        ["K1:13 > K2:13", "K2:13 > K3:13", "TB1:1 > K1:13"],
    ),
    "a jumpered contact alone on a sheet, with its row from the bank": (
        K1.format(ON_TB1)
        + K2
        + FEED
        + AT_TB1
        + ROW1
        + COIL1
        + COIL2
        + AT_TB1.replace("Rows", "More")
        + ROW2,
        ["K1:13", "K2:13"],
        ["K1:13 > K2:13", "TB1:1 > K1:13"],
    ),
    # V1 is drawn on two sheets, and neither has a line for the jumper to K1:13.
    "a contact jumpered from a common that two sheets draw": (
        PLC.format('"V2": P')
        + K1.format('.pin("13", PLC1["V1"])')
        + FEED
        + AT_TB1
        + ROW1.replace("R1", "R3")
        + COIL1
        + AT_TB1.replace("Rows", "More")
        + Y1
        + ROWS.replace("Rows", "Last")
        + Y2,
        ["K1:13"],
        ["PLC1:V1 > K1:13"],
    ),
    "a common of a PLC jumpered from the one before it": (
        PLC.format('"V1": TB1.P') + 'PLC1.pin("V2", PLC1["V1"])\n' + FEED + AT_TB1 + Y1 + Y6,
        ["PLC1:V1", "PLC1:V2"],
        ["PLC1:V1 > PLC1:V2", "TB1:1 > PLC1:V1"],
    ),
    "a coil, with its row from the rail": (
        K1.format('.pin("A1", TB1.P).spare("contact")') + FEED + ROWS + COIL1,
        ["K1:A1"],
        ["TB1:1 > K1:A1"],
    ),
    "a coil jumpered from one that the bank feeds": (
        K1.format('.spare("contact")')
        + 'with MAIN: K2 = ControlRelay("K2").pin("A1", K1["A1"]).spare("contact")\n'
        + FEED
        + AT_TB1
        + COIL1
        + COIL2,
        ["K1:A1", "K2:A1"],
        ["K1:A1 > K2:A1", "TB1:1 > K1:A1"],
    ),
    "a supply jumpered from another one": (
        SUPPLIES
        + 'PS2.pin({"L": PS1["L"], "N": PS1["N"]})\n'
        + 'with Sheet("Rows"):\n    with power(TB3.L, ret=AC2):\n'
        + "        load(PS1)\n        load(PS2)\n",
        ["PS1:L", "PS2:L"],
        ["PS1:L > PS2:L", "TB3:1 > PS1:L"],
    ),
}
"""Drawings where a row adds no wire, some pins, and each wire on them."""

KEPT = {
    "the row starts at the terminal that the .pin() names": (
        PLC_TB1 + FEED + ROWS.replace("power(P,", "power(TB1[3],") + Y1,
        ["PLC1:V1"],
        ["TB1:3 > PLC1:V1"],
    ),
    "the row and the .pin() start at one rail": (
        PLC.format('("V1", "V2"): P') + ROWS + Y1,
        ["PLC1:V1"],
        ["P > PLC1:V1"],
    ),
    # The `.pin()` of the lamp starts at V1, so nothing but the row feeds V1.
    "a lamp takes its feed from the common": (
        PLC.format('"V2": P')
        + 'with Location("Door"): LT1 = PilotLight("LT1").pin("X1", PLC1["V1"])\n'
        + ROWS
        + Y1
        + "        load(LT1)\n",
        ["PLC1:V1"],
        ["P > PLC1:V1", "PLC1:V1 > LT1:X1"],
    ),
    "a block that starts at the pin itself": (
        'with MAIN: R5 = RS4N_DE("R5").pin("13", TB1.P)\n'
        + 'R5.spare("coil[2..4]", "ch[2..4]")\n'
        + FEED
        + ROWS
        + "        load(R5.coil[1])\n"
        + '    with power(R5["13"], ret=M):\n        with wire(R5.ch[1]): load(R1)\n',
        ["R5:13"],
        ["TB1:1 > R5:13"],
    ),
    "the row and the .pin() start at one name, which two supplies share": (
        'with MAIN: CS1, LT9 = CurrentSwitch("CS1").spare("contact"), PilotLight("LT9")\n'
        + 'AC1, AC2 = Rail.supply("AC1", neutral="AC2", volts="120vac")\n'
        + 'with MAIN: PS1 = PowerSupply("PS1").pin(Earth, PE)\n'
        + 'with MAIN: PS2 = PowerSupply("PS2").pin(Earth, PE).pin("-", PS1.neg("V0"))\n'
        + K1.format('.pin("13", PS2.neg("V0"))')
        + 'with Sheet("Supply"):\n    with power(AC1, ret=AC2):\n'
        + "        load(PS1)\n        load(PS2)\n"
        + '    with power(PS2.pos("V25"), ret=PS2.neg("V0")): load(LT9)\n'
        + '    with power(PS1.neg("V0"), ret=PS1.pos("V24")):\n'
        + "        with wire(CS1.line, K1.contact): load(R1)\n"
        + COIL1,
        ["K1:13"],
        ["V0 > K1:13"],
    ),
}
"""Drawings where the row has a wire of its own, or shares the wire of the `.pin()`."""

TWICE = {
    "another bank": (
        PLC_TB1 + FEED + FEED_TB2 + AT_TB2 + Y1,
        ["PLC1:V1 TB1.P, and the drawing also feeds it from TB2.P"],
    ),
    "another terminal of the bank": (
        PLC.format('"V1": TB1[2], "V2": P') + FEED + ROWS.replace("power(P,", "power(TB1[3],") + Y1,
        ["PLC1:V1 TB1[2], and the drawing also feeds it from TB1[3]"],
    ),
    "a terminal in the row": (
        PLC_TB1 + FEED + ROWS + "        with wire(TB2[7], PLC1.y[1]): load(R1)\n",
        ["PLC1:V1 TB1.P, and the drawing also feeds it from TB2[7]"],
    ),
    "a terminal in the row, and a bank that feeds more": (
        PLC.format('"V1": TB1.P, "V2": P')
        + FEED
        + "    with power(TB1.P): feed(TB2.P)\n"
        + ROWS
        + "        with wire(TB2[7], PLC1.y[1]): load(R1)\n",
        ["PLC1:V1 TB1.P, and the drawing also feeds it from TB2[7]"],
    ),
    "the name of a terminal": (
        PLC_TB1
        + FEED
        + "    with power(P):\n        with wire(TB2[7]) as X: ...\n"
        + ROWS.replace("power(P,", "power(X,")
        + Y1,
        ["PLC1:V1 TB1.P, and the drawing also feeds it from TB2[7]"],
    ),
    "a core": (
        'with FIELD: LSF = LimitSwitch("LSF").pin("13", TB1.P)\n'
        + 'W1 = Cable("W1", cores=["C1", "C2"], ends=(MAIN, FIELD))\n'
        + FEED
        + ROWS
        + "        with wire(W1.C1, LSF.no, W1.C2): load(R1)\n",
        ["LSF:13 TB1.P, and the drawing also feeds it from W1.C1"],
    ),
    "a screw": (
        K1.format('.pin("13", P).spare("14")')
        + K2.replace('K1["13"]', "TB1.P")
        + FEED
        + ROWS
        + COIL1
        + COIL2
        + AT_K1
        + ROW2,
        ['K2:13 TB1.P, and the drawing also feeds it from K1["13"]'],
    ),
    "another part": (
        K1.format('.pin("13", TB2.P)')
        + 'with MAIN: LS1 = LimitSwitch("LS1")\n'
        + ROWS
        + COIL1
        + "        with wire(LS1.no):\n            feed(TB2.P)\n    "
        + ROW1,
        ['K1:13 TB2.P, and the drawing also feeds it from LS1["14"]'],
    ),
    "a feed() that ends on the contact": (
        K1.format(ON_TB1)
        + FEED
        + ROWS
        + COIL1
        + "        feed(K1.contact)\n    with power(K1.contact, ret=M): load(R1)\n",
        ["K1:13 TB1.P, and the drawing also feeds it from P"],
    ),
    "a base with supplied jumpers": (
        'with MAIN: R5 = RS4N_DE("R5").pin("13..16", TB1.P, jumpered=True)\n'
        + 'R5.spare("2", "3", "4", "6", "7", "8", "10", "11", "12")\n'
        + FEED
        + FEED_TB2
        + AT_TB2
        + "        with wire(R5.ch[1]): load(R1)\n        load(R5.coil[1])\n",
        ["R5:13 TB1.P, and the drawing also feeds it from TB2.P"],
    ),
    # The rest of the run and R6 have no other feed than R5:13, so 13 has to stay in the .pin().
    "a ring of jumpered runs": (
        "".join(
            f'with MAIN: {r} = RS4N_DE("{r}").spare("1..8", "10", "11", "12")\n'
            for r in ("R5", "R6")
        )
        + 'R5.pin("13..16", R6["16"], jumpered=True)\n'
        + 'R6.pin("13..16", R5["16"], jumpered=True)\n'
        + ROWS
        + "        with wire(R5.ch[1]): load(R1)\n"
        + '    with power(R5["16"], ret=M):\n        with wire(R6.ch[1]): load(R2)\n',
        ['R5:13 R6["16"], and the drawing also feeds it from P'],
    ),
    "a jumpered run from a contact, and a row from another bank": (
        'with MAIN: R5 = RS4N_DE("R5").spare("1..8", "10", "11", "12")\n'
        + K1.format(ON_TB1)
        + 'R5.pin("13..16", K1["13"], jumpered=True)\n'
        + FEED
        + FEED_TB2
        + ROWS
        + ROW2.replace("K2", "K1")
        + COIL1
        + AT_TB2
        + "        with wire(R5.ch[1]): load(R1)\n",
        ['R5:13 K1["13"], and the drawing also feeds it from TB2.P'],
    ),
    "a sensor": (
        'with MAIN: CS1 = CurrentSwitch("CS1").spare("contact")\n'
        + K1.format(ON_TB1)
        + FEED
        + ROWS
        + COIL1
        + "        with wire(CS1.line, K1.contact): load(R1)\n",
        ["K1:13 TB1.P, and the drawing also feeds it from P"],
    ),
    "a rail in the .pin(), and a bank in the row": (
        PLC.format('("V1", "V2"): P') + FEED + AT_TB1 + Y1,
        ["PLC1:V1 P, and the drawing also feeds it from TB1.P"],
    ),
    "a row from the rail, and one from another bank": (
        PLC_TB1 + FEED + FEED_TB2 + ROWS + Y1 + AT_TB2 + Y2,
        ["PLC1:V1 TB1.P, and the drawing also feeds it from TB2.P"],
    ),
    "a jumpered contact, and a row from another bank": (
        K1.format(ON_TB1)
        + K2
        + FEED
        + FEED_TB2
        + AT_TB1
        + ROW1
        + COIL1
        + COIL2
        + AT_TB2.split("\n", 1)[1]
        + ROW2,
        ['K2:13 K1["13"], and the drawing also feeds it from TB2.P'],
    ),
    # The page of a block that starts at K1:13 is wrong when the row of K1 is on another sheet.
    "a jumpered contact on another sheet, and a row from another bank": (
        K1.format(ON_TB1) + K2 + FEED + FEED_TB2 + AT_TB1 + ROW1 + COIL1 + COIL2 + AT_TB2 + ROW2,
        ['K2:13 K1["13"], and the drawing also feeds it from TB2.P'],
    ),
    "a jumpered common, with one row from the contact and one from its bank": (
        PLC.format('"V2": P')
        + K1.format("")
        + 'PLC1.pin("V1", K1["13"])\n'
        + FEED
        + AT_TB1
        + ROW1.replace("R1", "R3")
        + COIL1
        + AT_K1
        + Y1
        + AT_TB1.split("\n", 1)[1]
        + Y2,
        ['PLC1:V1 K1["13"], and the drawing also feeds it from TB1.P'],
    ),
    "a jumpered contact behind a breaker": (
        BREAKER
        + K1.format("")
        + K2
        + ROWS
        + COIL1
        + COIL2
        + "        with wire(CB1):\n    "
        + ROW1
        + "    "
        + ROW2,
        ['K2:13 K1["13"], and the drawing also feeds it from CB1["2"]'],
    ),
    "a jumpered contactor behind a breaker": (
        CONTACTORS,
        [
            f'C2:{pin} C1["{pin}"], and the drawing also feeds it from CB1["{at}"]'
            for pin, at in (("1L1", 2), ("3L2", 4), ("5L3", 6))
        ],
    ),
    "a chain of contacts, and rows from the first": (
        K1.format(ON_TB1)
        + K2
        + K3
        + FEED
        + AT_TB1
        + ROW1
        + COIL1
        + COIL2
        + COIL3
        + AT_K1
        + ROW2
        + ROW3,
        ['K3:13 K2["13"], and the drawing also feeds it from K1["13"]'],
    ),
    "a ring of contacts on a bank": (
        K1.format("") + K2 + RING + FEED + AT_TB1 + ROW1 + ROW2 + COIL1 + COIL2,
        [
            'K1:13 K2["13"], and the drawing also feeds it from TB1.P',
            'K2:13 K1["13"], and the drawing also feeds it from TB1.P',
        ],
    ),
    "a ring of contacts on a rail": (
        K1.format("") + K2 + RING + ROWS + ROW1 + ROW2 + COIL1 + COIL2,
        [
            'K1:13 K2["13"], and the drawing also feeds it from P',
            'K2:13 K1["13"], and the drawing also feeds it from P',
        ],
    ),
    # Each common is bonded to earth, and so is M. A bond is no feed.
    "a ring of commons that are bonded to earth": (
        'with MAIN: CD, CE = Sinks("CD"), Sinks("CE")\n'
        + 'CD.pin("C", CE["C"])\nCE.pin("C", CD["C"])\n'
        + 'with Sheet("Feed"):\n    with power(M): feed(PE)\n'
        + '    with power(CD["C"]): feed(PE)\n    with power(CE["C"]): feed(PE)\n'
        + 'with Sheet("Rows"):\n    with power(M):\n'
        + "        with wire(CD.y[1]) as X: ...\n        with wire(CE.y[1]) as Y: ...\n"
        + "    with power(P, ret=X): load(R1)\n    with power(P, ret=Y): load(R2)\n",
        [
            'CD:C CE["C"], and the drawing also feeds it from M',
            'CE:C CD["C"], and the drawing also feeds it from M',
        ],
    ),
    "an odd return": (
        'with MAIN: CD = SinksTo("CD").pin("C", TB1.M)\n'
        + "R1.pin(Return, And(CD.y[1], M))\n"
        + FEED_M
        + 'with Sheet("Rows"):\n    with power(P): load(R1)\n',
        ["CD:C TB1.M, and the drawing also feeds it from M"],
    ),
    "two rows from another bank": (
        PLC_TB1
        + FEED
        + FEED_TB2
        + AT_TB2
        + Y1
        + AT_TB2.split("\n", 1)[1].replace("TB2.P", "TB2[2]")
        + Y2,
        ["PLC1:V1 TB1.P, and the drawing also feeds it from TB2.P and TB2[2]"],
    ),
    "a lamp jumpered from another one, and a row from another bank": (
        'with MAIN: LT1 = PilotLight("LT1")\n'
        + 'with MAIN: LT2 = PilotLight("LT2").pin("X1", LT1["X1"])\n'
        + FEED
        + FEED_TB2
        + AT_TB1
        + "        load(LT1)\n"
        + AT_TB2
        + "        load(LT2)\n",
        ['LT2:X1 LT1["X1"], and the drawing also feeds it from TB2.P'],
    ),
    "a motor jumpered from another one behind a breaker": (
        """\
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
with MAIN:
    CB1, MT1 = Breaker("CB1", poles=3), Motor("MT1").pin(Earth, PE)
    MT2 = Motor("MT2").pin(Earth, PE).pin({f"T{n}": MT1[f"T{n}"] for n in (1, 2, 3)})
with Sheet("Motors"):
    with power(L1, L2, L3), wire(CB1):
        load(MT1)
        load(MT2)
""",
        [
            f'MT2:T{n} MT1["T{n}"], and the drawing also feeds it from CB1["{2 * n}"]'
            for n in (1, 2, 3)
        ],
    ),
    "an input of a PLC, and a row through another terminal": (
        PLC.format('("V1", "V2"): P').replace("X1..X8", "X2..X8")
        + 'PLC1.pin("X1", TB2[7])\n'
        + 'with MAIN: LS1 = LimitSwitch("LS1")\n'
        + ROWS
        + "        with wire(LS1.no):\n            feed(TB2[7])\n"
        + "            with wire(TB2[8]): sense(PLC1.x[1])\n",
        ["PLC1:X1 TB2[7], and the drawing also feeds it from TB2[8]"],
    ),
}
"""Drawings where a pin is fed from more than one place, and what each warning says."""

WRONG_PAGE = {"a sensor", "a terminal in the row, and a bank that feeds more"}
"""The cases of `TWICE` that also have a `page-mismatch`.

In the first, the wire of the `.pin()` and the loop of the sensor don't fit. In
the second, no row of the page starts at TB1, which feeds another bank too.
Both faults go away when the pin has one feed.
"""


def whole(body: str) -> str:
    """Return the drawing of *body*, with a `.spare()` for each device and output that no row uses."""
    body = "".join(
        [body, *(f"R{n}.spare()\n" for n in (1, 2, 3) if not re.search(rf"\bR{n}\b", body))]
    )
    unused = [f'"Y{n}"' for n in (1, 2, 6) if f"y[{n}]" not in body]
    return HEAD + body + (f"PLC1.spare({', '.join(unused)})\n" if "PLC1" in body and unused else "")


def drawing(folder: Path, body: str) -> BuiltProject:
    """Return the build of the drawing of *body*."""
    path = folder / "panel.py"
    path.write_text(whole(body), encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def wires_on(built: BuiltProject, pins: list[str]) -> list[str]:
    """Return each wire of *built* that ends on one of *pins*, sorted."""
    pairs = [(str(w.start), str(w.end)) for w in built.wires if w.kind == "wire"]
    return sorted(f"{a} > {b}" for a, b in pairs if a in pins or b in pins)


def shuffled(folder: Path, body: str, seed: int) -> BuiltProject:
    """Return the build of the drawing of *body* with its statements in another order."""
    path = folder / "panel.py"
    path.write_text(whole(body), encoding="utf-8")
    project = ferrule.record(path)
    mix = random.Random(seed)
    for items in (project.sheets, project.devices, project.pin_decls, project.strips):
        mix.shuffle(items)
    for sheet in project.sheets:
        mix.shuffle(sheet.body)
        for block in sheet.body:
            mix.shuffle(block.body)
    return ferrule.build(project)


def warned(built: BuiltProject) -> list[str]:
    """Return the text of each `pin-fed-twice` warning of *built*."""
    return [f.problem for f in built.warnings if f.code == "pin-fed-twice"]


def page_codes(built: BuiltProject, way: str) -> set[str]:
    """Return the codes of the findings about the pages of *built*."""
    return {f.code for f in package(built, STYLES[way]).findings}


@pytest.mark.parametrize("way", STYLES)
@pytest.mark.parametrize("case", ONE)
def test_a_row_adds_no_wire_and_its_page_is_right(tmp_path: Path, case: str, way: str) -> None:
    body, pins, wires = ONE[case]
    built = drawing(tmp_path, body)
    assert built.errors == []
    assert wires_on(built, pins) == wires
    assert warned(built) == []
    assert "page-mismatch" not in page_codes(built, way)


@pytest.mark.parametrize("case", KEPT)
def test_a_row_keeps_the_wire_that_feeds_the_pin(tmp_path: Path, case: str) -> None:
    body, pins, wires = KEPT[case]
    built = drawing(tmp_path, body)
    assert built.errors == []
    assert wires_on(built, pins) == wires
    assert warned(built) == []


@pytest.mark.parametrize("way", STYLES)
@pytest.mark.parametrize("case", TWICE)
def test_one_warning_for_each_pin_names_each_place(tmp_path: Path, case: str, way: str) -> None:
    body, says = TWICE[case]
    built = drawing(tmp_path, body)
    assert built.errors == []
    assert warned(built) == [
        "{} is fed from more than one place. Its .pin() feeds it from {}.".format(
            *each.split(" ", 1)
        )
        for each in says
    ]
    for finding in built.warnings:
        if finding.code == "pin-fed-twice":
            pin = finding.problem.split()[0]
            assert len(wires_on(built, [pin])) > 1
            assert finding.hint == (
                f"feed {pin} in one place: take {pin.split(':')[1]} out of the .pin(), "
                "or start the row at the strip or the rail that feeds the .pin()"
            )
    assert ("page-mismatch" in page_codes(built, way)) == (case in WRONG_PAGE)
    assert json.loads(json.dumps(built.as_dict()["fed_twice"])) == [str(w) for w in built.fed_twice]


@pytest.mark.parametrize("case", [*ONE, *TWICE])
def test_the_order_of_the_file_changes_no_wire_and_no_warning(tmp_path: Path, case: str) -> None:
    body = (ONE | TWICE)[case][0]

    def found(built: BuiltProject) -> tuple[list[list[str]], list[str]]:
        # The order of the rows decides the terminal of a bank and the direction of a jumper.
        ends = [(str(w.start), str(w.end)) for w in built.wires if w.kind == "wire"]
        wires = [sorted(re.sub(r"^(TB.):[1-6]$", r"\1", end) for end in pair) for pair in ends]
        return sorted(wires), sorted(warned(built))

    first = found(drawing(tmp_path, body))
    for seed in range(3):
        assert found(shuffled(tmp_path, body, seed)) == first


@pytest.mark.parametrize("change", ["no terminal", "no wire"])
def test_a_page_that_leaves_out_the_wire_of_the_pin_has_a_fault(
    tmp_path: Path, change: str
) -> None:
    built = drawing(tmp_path, ONE["an output"][0])
    page = grids(built)[1]
    assert mismatches(built, built.sheets[1], [page]) == []
    cells = dict(page.cells)
    screw, line, part = (1, 1), (1, 2), (1, 3)
    if change == "no terminal":
        cells[screw] = cells[line]
    else:
        port = cells[part].w
        assert port is not None and str(port.pin) == "PLC1:V1"
        cells[part] = replace(cells[part], w=replace(port, wire=None, wires=()))
    found = mismatches(built, built.sheets[1], [replace(page, cells=cells)])
    assert [f.code for f in found] == ["page-mismatch"]


def test_a_fault_at_another_pin_of_the_bank_is_reported(tmp_path: Path) -> None:
    """K2:13 has two feeds, and the page of K1 leaves out the terminal of TB1 that feeds K1:13."""
    k2 = K1.replace("K1", "K2")
    more = AT_TB2 + ROW2 + COIL2
    body = K1.format(ON_TB1) + k2.format(ON_TB1) + FEED + FEED_TB2 + ROWS + ROW1 + COIL1 + more
    built = drawing(tmp_path, body)
    assert [text.split()[0] for text in warned(built)] == ["K2:13"]
    page = grids(built)[1]
    assert mismatches(built, built.sheets[1], [page]) == []
    cells = dict(page.cells)
    cells[1, 1] = cells[1, 2]
    (found,) = mismatches(built, built.sheets[1], [replace(page, cells=cells)])
    assert found.code == "page-mismatch"
    assert "TB1:1 to K1:13" in found.problem
