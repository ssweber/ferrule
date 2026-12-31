"""Test a row into a pin that a `.pin()` feeds, such as V1 of a PLC output.

The row can add no wire there (`ONE`), or share the wire of the
`.pin()` (`KEPT`). In every other case the pin has more than one wire and one
`pin-fed-twice` warning (`TWICE`). The rows of `STARTS` lead into R5:15. The supplied
jumpers of a `.pin()` feed it there, or an ordinary `.pin()` does (`start_drawing`).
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


def base(tag: str, *used: int) -> str:
    """Return a relay base whose contacts *used* have rows. The coils and the other contacts are spare."""
    spare = "".join(f', "{8 + n}"' for n in range(1, 5) if n not in used)
    return f'with MAIN: {tag} = RS4N_DE("{tag}").spare("1..8"{spare})\n'


def run(at: str, *used: int, tag: str = "R5") -> str:
    """Return a relay base whose supplied jumpers link 13 to 16, with the feed from *at*."""
    return base(tag, *used) + f'{tag}.pin("13..16", {at}, jumpered=True)\n'


PARTS = {
    "FU1": 'with MAIN: FU1 = Fuse("FU1", amps=2)\n',
    "CS1": 'with MAIN: CS1 = CurrentSwitch("CS1").spare("contact")\n',
    "W1": 'W1 = Cable("W1", cores=["C1", "C2"], ends=(MAIN, FIELD))\n',
    "K1": K1.format('.pin("13", TB1.P).spare("14")') + ROWS.replace("Rows", "Coil") + COIL1,
    "R6": run("P", tag="R6"),
}
"""The other parts of a drawing, by the tag that its rows or its `.pin()` name."""

RUNS = ("P", "TB1.P", "TB1[2]", 'K1["13"]', 'R6["16"]')
"""The places that feed the run of R5."""

INTO = "with wire({}R5.ch[3]): load(R1)"
STARTS = {
    "the rail": ("P", INTO.format("")),
    "the bank": ("TB1.P", INTO.format("")),
    "terminal 1 of the bank": ("TB1[1]", INTO.format("")),
    "terminal 2 of the bank": ("TB1[2]", INTO.format("")),
    "a contact that the bank feeds": ('K1["13"]', INTO.format("")),
    "another bank": ("TB2.P", INTO.format("")),
    "the bank in the row": ("P", INTO.format("TB1.P, ")),
    "terminal 1 in the row": ("P", INTO.format("TB1[1], ")),
    "terminal 3 in the row": ("P", INTO.format("TB1[3], ")),
    "a terminal in the row": ("P", INTO.format("TB2[7], ")),
    "another bank in the row": ("P", INTO.format("TB2.P, ")),
    "two terminals in the row": ("P", INTO.format("TB2[7], TB2[8], ")),
    "a core in the row": ("P", INTO.format("W1.C1, ")),
    "a feed() from the rail": ("P", "feed(R5.ch[3])"),
    "a feed() from the bank": ("TB1.P", "feed(R5.ch[3])"),
    "a feed() through a terminal": ("P", "with wire(TB2[7]): feed(R5.ch[3])"),
}
"""The `power()` and the row of each way into R5:15."""

OWN_WIRE = {
    "another bank",
    "a terminal in the row",
    "another bank in the row",
    "two terminals in the row",
    "a core in the row",
    "a feed() through a terminal",
}
"""The cases of `STARTS` that bring a wire of their own into R5:15, whatever feeds the run."""

CH1 = "        with wire(R5.ch[1]): load(R2)\n"
CH2 = "        with wire(R5.ch[2]): load(R1)\n"
CH3 = "        with wire(R5.ch[3]): load(R1)\n"
R6_CH3 = "        with wire(R6.ch[3]): load(R3)\n"
MORE = 'with Sheet("More"):\n    with power({}, ret=M):\n'
FROM_R5 = run('R5["16"]', 3, tag="R6")
LOOP = base("R6", 3) + run('R6["16"]', 3) + 'R6.pin("13..16", R5["16"], jumpered=True)\n'
ON_RUN = {
    "the feed pin of the run": (
        run("P", 1, 3) + ROWS + CH1 + MORE.format('R5["13"]') + CH3,
        ["P > R5:13"],
    ),
    "the next pin of the run": (
        run("P", 1, 3) + ROWS + CH1 + MORE.format('R5["14"]') + CH3,
        ["P > R5:13"],
    ),
    "another pin of the run, into its feed pin": (
        run("P", 1, 3) + MORE.format('R5["14"]') + CH1 + CH3,
        ["P > R5:13"],
    ),
    "the last pin of a run on a bank": (
        run("TB1.P", 1, 3) + FEED + ROWS + CH1 + '    with power(R5["16"], ret=M):\n' + CH3,
        ["TB1:1 > R5:13"],
    ),
    "a pin of the run that feeds the run": (
        run("P", 1) + FROM_R5 + ROWS + CH1 + MORE.format('R5["15"]') + R6_CH3,
        ["P > R5:13", "R5:16 > R6:13"],
    ),
    "a pin of a loop of runs": (
        LOOP + ROWS + CH3 + MORE.format('R5["15"]') + R6_CH3,
        ["P > R5:15", "R5:16 > R6:13", "R6:16 > R5:13"],
    ),
    "the terminal that feeds the run, around two rows": (
        run("TB1.P", 1, 3) + ROWS + f"        with wire(TB1[1]):\n    {CH1}    {CH3}",
        ["TB1:1 > R5:13"],
    ),
    "the terminal that feeds the run, at the power()": (
        run("TB1.P", 1, 3) + FEED + MORE.format("TB1[1]") + CH1 + CH3,
        ["TB1:1 > R5:13"],
    ),
}
"""Drawings where each row starts at a pin or at the feed of a run, and each wire of the runs."""

FEED_TB2_7 = "    with power(P): feed(TB2[7])\n    with power(P): feed(TB2[8])\n"
MEETING = {
    f"two runs, on {a} and {b}, and a row from {at}": (
        base("R5", 2)
        + f'R5.pin(("13", "14"), {a}, jumpered=True)\n'
        + f'R5.pin(("15", "14"), {b}, jumpered=True).pin("16", P)\n'
        + FEED
        + FEED_TB2
        + FEED_TB2_7
        + MORE.format(at)
        + CH2
    )
    for a, b in (("TB2[7]", "TB2[8]"), ("TB1[1]", "TB1[2]"))
    for at in (a, b, "P")
}
"""Drawings where the supplied jumpers of two runs meet at R5:14, and a row leads there."""

TWO_INTO_LOOP = (
    LOOP
    + FEED
    + FEED_TB2_7
    + MORE.format("TB2[7]")
    + CH3
    + "    with power(TB2[8], ret=M):\n"
    + R6_CH3
)

HINTS = {
    "a rail": ("P", "", "TB2[7], ", "", ""),
    "a bank": (
        "TB1.P",
        "",
        "TB1[3], TB2[7], ",
        ". If nothing else feeds TB1.P, add a row that ends with feed(TB1.P)",
        "TB1.P",
    ),
    "a terminal": (
        "TB1[2]",
        "",
        "TB1[3], ",
        ". If nothing else feeds TB1[2], add a row that ends with feed(TB1[2])",
        "TB1[2]",
    ),
    "a contact": (
        'K1["13"]',
        FEED,
        "TB2[7], ",
        '. If nothing else feeds K1["13"], add a row that ends on that part with feed()',
        "",
    ),
    "a fuse": (
        'FU1["2"]',
        "",
        "FU1, TB2[7], ",
        '. If nothing else feeds FU1["2"], add a row that ends on that part with feed()',
        "FU1",
    ),
}
"""The feed of a run, another sheet, what the row names, the end of the hint, and what the hint feeds."""

TWO_ON_LINK = (
    """class Card(PlcModule):
    terminals = ("V1", "V2", "Y1", "Y2", "Y3")
    links = (("V1", "V2"),)
    y = Each()
    def define(self):
        return super().define() | {
            "y[1]": Through("V1", "Y1", symbol="plc_output"),
            "y[2]": Through("V2", "Y2", symbol="plc_output"),
            "y[3]": Through("V2", "Y3", symbol="plc_output"),
        }
with MAIN: CD = Card("CD").pin(("V1", "V2"), K1["13"], jumpered=True).spare("Y1")
"""
    + ROWS.replace("Rows", "Loads").replace("power(P,", 'power(K1["13"],')
    + "        with wire(CD.y[2]): load(R1)\n"
    + "    with power(P, ret=M):\n"
    + "        with wire(CD.y[3]): load(R2)\n"
)
"""Two rows into V2 of a card, which a supplied jumper links to V1. The first starts at the feed of V1."""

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


def start_drawing(at: str, start: str, *, jumpered: bool) -> str:
    """Return a drawing with the row of *start* into R5:15, which a `.pin()` feeds from *at*.

    A *jumpered* `.pin()` puts R5:13 to 16 on *at*, and an ordinary one puts only R5:15 there.
    """
    power, row = STARTS[start]
    parts = "".join(text for tag, text in PARTS.items() if tag in f"{at} {power} {row}")
    pins = f'R5.pin("15", {at}).spare("13", "14", "16")\n'
    body = run(at, 3) if jumpered else base("R5", 3) + pins
    body = parts + body + FEED + FEED_TB2 + MORE.format(power) + f"        {row}\n"
    if "feed(" in row:
        body += 'with Sheet("End"):\n    with power(R5.ch[3], ret=M): load(R1)\n'
    return body


ORDERS = {case: body for case, (body, *_) in (ONE | TWICE | ON_RUN).items()} | MEETING
ORDERS |= {"two rows into a loop of runs": TWO_INTO_LOOP}
ORDERS |= {
    f"{start}, and a run on {at}": start_drawing(at, start, jumpered=True)
    for at in RUNS
    for start in STARTS
}


@pytest.mark.parametrize("case", ORDERS)
def test_the_order_of_the_file_changes_no_wire_and_no_warning(tmp_path: Path, case: str) -> None:
    body = ORDERS[case]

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


@pytest.mark.parametrize("start", STARTS)
@pytest.mark.parametrize("at", RUNS)
def test_a_jumpered_pin_has_the_feeds_of_an_ordinary_pin(
    tmp_path: Path, at: str, start: str
) -> None:
    """A supplied jumper changes only the pin that the wire of the `.pin()` ends on."""

    def feeds(built: BuiltProject) -> list[str]:
        # The strip that a wire starts at is enough, because the build picks the terminal.
        pins = [f"R5:{n}" for n in range(13, 17)]
        starts = [str(w.start) for w in built.wires if w.kind == "wire" and str(w.end) in pins]
        return sorted({re.sub(r"^TB1:.$", "TB1", start) for start in starts})

    built = drawing(tmp_path, start_drawing(at, start, jumpered=True))
    other = drawing(tmp_path, start_drawing(at, start, jumpered=False))
    assert built.errors == other.errors == []
    assert feeds(built) == feeds(other)
    assert warned(built) == warned(other)
    assert len(wires_on(built, ["R5:15"])) == len(warned(built))
    if start in OWN_WIRE:
        assert len(warned(built)) == 1
        for way in STYLES:
            # No row leads into R5:13, so a page can leave out the wire of the .pin() there.
            faults = [f.message for f in package(built, STYLES[way]).findings]
            assert not [text for text in faults if "R5:15" in text]


@pytest.mark.parametrize("jumpered", [True, False])
def test_the_screw_of_a_supply_is_another_place_than_its_name(
    tmp_path: Path, jumpered: bool
) -> None:
    at = 'PS1.pos("V24")'
    pin = f'R5.pin("15", {at}).spare("13", "14", "16")\n'
    body = (
        'AC1, AC2 = Rail.supply("AC1", neutral="AC2", volts="120vac")\n'
        + 'with MAIN: PS1 = PowerSupply("PS1").pin(Earth, PE)\n'
        + (run(at, 3) if jumpered else base("R5", 3) + pin)
        + 'with Sheet("Supply"):\n    with power(AC1, ret=AC2): load(PS1)\n'
        + '    with power(PS1["+"], ret=PS1["-"]):\n'
        + CH3
    )
    built = drawing(tmp_path, body)
    assert built.errors == []
    assert "PS1:+ > R5:15" in wires_on(built, ["R5:15"])
    assert [text.split()[0] for text in warned(built)] == ["R5:15"]


@pytest.mark.parametrize("case", ON_RUN)
def test_a_row_that_starts_on_the_run_adds_no_wire(tmp_path: Path, case: str) -> None:
    body, wires = ON_RUN[case]
    built = drawing(tmp_path, body)
    assert built.errors == []
    pins = [f"{tag}:{n}" for tag in ("R5", "R6") for n in range(13, 17)]
    assert wires_on(built, pins) == wires
    assert warned(built) == []


@pytest.mark.parametrize("case", MEETING)
def test_a_pin_where_two_runs_meet_has_the_feeds_of_both(tmp_path: Path, case: str) -> None:
    built = drawing(tmp_path, MEETING[case])
    assert built.errors == []
    assert wires_on(built, ["R5:14"]) == warned(built) == []


def test_the_second_row_into_a_loop_of_runs_has_a_warning(tmp_path: Path) -> None:
    built = drawing(tmp_path, TWO_INTO_LOOP)
    assert wires_on(built, ["R5:15", "R6:15"]) == ["TB2:7 > R5:15", "TB2:8 > R6:15"]
    assert [text.split()[0] for text in warned(built)] == ["R6:15"]


def test_a_row_through_a_sensor_into_a_jumpered_pin_has_a_wire(tmp_path: Path) -> None:
    row = ROWS + "        with wire(CS1.line, R5.ch[3]): load(R1)\n"
    built = drawing(tmp_path, PARTS["CS1"] + run("P", 3) + row)
    assert built.errors == []
    assert wires_on(built, ["R5:13", "R5:15"]) == ["P > R5:13", "P > R5:15"]
    (found,) = [f for f in built.warnings if f.code == "pin-fed-twice"]
    assert found.hint == (
        "take 15 out of the jumpered .pin(), because the jumper feeds it past CS1.line"
    )
    fixed = drawing(
        tmp_path, PARTS["CS1"] + base("R5", 3) + 'R5.pin("13..14", P, jumpered=True)\n' + row
    )
    assert fixed.errors == []
    assert wires_on(fixed, ["R5:15"]) == ["P > R5:15"]
    assert warned(fixed) == []


def test_two_rows_into_one_linked_pin_add_no_wire_when_one_starts_at_the_feed(
    tmp_path: Path,
) -> None:
    """The wire of the `.pin()` ends on V1. So no line of a page needs a wire of its own on V2."""
    built = drawing(tmp_path, PARTS["K1"] + FEED + TWO_ON_LINK)
    assert built.errors == []
    assert wires_on(built, ["CD:V1", "CD:V2"]) == ["K1:13 > CD:V1"]
    assert warned(built) == []


@pytest.mark.parametrize(
    ("at", "wires"),
    [
        ("P", ["P > R5:15"]),
        ("TB2[7]", ["TB2:7 > R5:15"]),
        ("TB1.P", []),
        ("TB1[3]", []),
        ('R5["13"]', []),
    ],
)
def test_a_pin_call_beside_a_run_has_its_wire(tmp_path: Path, at: str, wires: list[str]) -> None:
    """Two ordinary `.pin()`s that feed one pin from two places have no finding either."""
    pin = f'R5.pin("15", {at})\n'
    built = drawing(tmp_path, run("TB1.P", 1, 3) + pin + FEED + FEED_TB2_7 + ROWS + CH1 + CH3)
    assert built.errors == []
    assert wires_on(built, ["R5:15"]) == wires
    assert warned(built) == []


@pytest.mark.parametrize("case", HINTS)
def test_the_hint_of_a_jumpered_pin_works_as_written(tmp_path: Path, case: str) -> None:
    at, sheet, before, more, feed = HINTS[case]
    body = "".join(text for tag, text in PARTS.items() if tag in at) + run(at, 3) + sheet
    built = drawing(tmp_path, body + ROWS + f"        with wire({before}R5.ch[3]): load(R1)\n")
    assert built.errors == []
    (found,) = [f for f in built.warnings if f.code == "pin-fed-twice"]
    assert found.hint == (
        f"let the jumper alone feed R5:15: start the row with power({at}), "
        f"and name nothing between that point and the pin{more}"
    )
    body += MORE.format(at) + CH3 + (f"    with power(P): feed({feed})\n" if feed else "")
    fixed = drawing(tmp_path, body)
    assert fixed.errors == []
    assert wires_on(fixed, ["R5:15"]) == warned(fixed) == []


def test_the_hint_of_a_run_on_a_supply_output_asks_for_no_feed(tmp_path: Path) -> None:
    supply = 'with MAIN: PS1 = PowerSupply("PS1").pin(Earth, PE).spare("L", "N")\n'
    row = ROWS.replace("P, ret=M", 'PS1["+"], ret=PS1["-"]')
    row += "        with wire(TB2[7], R5.ch[3]): load(R1)\n"
    built = drawing(tmp_path, supply + run('PS1["+"]', 3) + row)
    assert built.errors == []
    (found,) = [f for f in built.warnings if f.code == "pin-fed-twice"]
    assert found.hint == (
        'let the jumper alone feed R5:15: start the row with power(PS1["+"]), '
        "and name nothing between that point and the pin"
    )


@pytest.mark.parametrize("second", ["P", "TB2.P"])
def test_a_page_that_leaves_out_the_feed_of_the_run_has_a_fault(
    tmp_path: Path, second: str
) -> None:
    """The fault stays when another pin of the run is fed twice."""
    body = run("TB1.P", 1, 3) + FEED + FEED_TB2 + ROWS + CH1 + MORE.format(second) + CH3
    built = drawing(tmp_path, body)
    assert [text.split()[0] for text in warned(built)] == ["R5:15"] * (second == "TB2.P")
    page = grids(built)[1]
    assert mismatches(built, built.sheets[1], [page]) == []
    cells = dict(page.cells)
    cells[1, 1] = cells[1, 2]
    (found,) = mismatches(built, built.sheets[1], [replace(page, cells=cells)])
    assert found.code == "page-mismatch"
    assert "TB1:1 to R5:13" in found.problem
