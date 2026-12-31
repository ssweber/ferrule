"""Device screws as places: `power(L1["X1"])`, `ret=L1["X2"]` and `.pin("X2", L1["X2"])`.

Each case builds a short drawing file. test_resolve.py builds the same texts
with their rows and declarations in other orders.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from refused import refused
from test_build import build_text, caret_text, codes, found
from test_ret import LS1, R1, R2, R3, panel
from test_strips import build_any, wires
from texts import without_ratings

import ferrule
from ferrule.built import BuiltProject
from ferrule.connect import collect
from ferrule.groups import groups
from ferrule.lock import read_lock
from ferrule.resolve import resolve

R4 = R1.replace("R1", "R4")
LS2 = LS1.replace("LS1", "LS2")
TB = 'TB = Strip("TB", T=Terminals(6, wires=4))'
CONTACTORS = (
    'X1, X2, X3 = Rail.supply("X1", "X2", "X3", volts="480vac"); PE = Rail.earth("PE")\n'
    'I1 = MechInterlock("I1")\n'
    'C1 = Contactor("C1").mount(I1)\n'
    'C2 = Contactor("C2").mount(I1)\n'
    'OL1 = Overload("OL1").spare("trip")\n'
    'MTR1 = Motor("MTR1").pin(Earth, PE)'
)
COILS = "with power(P, ret=N1):\n    load(C1.coil)\n    load(C2.coil)\n"
BANK = 'TB = Strip("TB", P=Bank(1), N=Bank(8))'
# The bare RelayModule has only screws. An RS4N_DE has a relay in each socket, so a row can
# name R5.coil[1] and R5.ch[2].
CARD = "from ferrule.hardware.automationdirect import RS4N_DE\n"
# The imports of a drawing here that writes its own device type.
PRIMITIVES = (
    "from ferrule.device import Device\n"
    "from ferrule.parts import Attach, Contact, Joins, Load, Pin, Source, Through, Transform\n"
)
COMMONS = (
    CARD + 'R5 = RS4N_DE("R5")\n'
    'R5.spare("5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15", "16")'
)
LOW_5 = COMMONS.replace('"5", "6"', '"6"')
HIGH_5 = (
    CARD + 'R5 = RS4N_DE("R5")\nR5.spare("1", "2", "3", "4", "5", "6", "7", "8", "10", "11", "12")'
)
LOW_6, HIGH_6 = LOW_5.replace("R5", "R6"), HIGH_5.replace("R5", "R6")
HIGH_TWO = HIGH_5.replace('"10", ', "")
RING_LOW = 'R5.pin("1..4", R6["4"], jumpered=True)\nR6.pin("1..4", R5["4"], jumpered=True)'
CHANNEL_2, CHANNEL_4 = (
    HIGH_5.replace('"10"', '"9"'),
    HIGH_5.replace('"10", "11", "12"', '"9", "10", "11"'),
)
RUN_HIGH = 'R5.pin("13..16", R1["A1"], jumpered=True)'
RUN_LOW = 'R5.pin("1..4", R1["A2"], jumpered=True)'
RING_HIGH = 'R5.pin("13..16", R6["16"], jumpered=True)\nR6.pin("13..16", R5["16"], jumpered=True)'
ROW_2 = "with power(P, ret=N1):\n    with wire(R5.ch[2]): load(R2)\n"
FROM_14 = 'with power(R5["14"], ret=N1): load(R1)'
FROM_16 = 'with power(R5["16"], ret=N1): load(R1)'
JOINED_FUSE = (
    PRIMITIVES + "class F2(Device):\n"
    '    path = Through("1", "2", symbol="fuse")\n'
    '    n = Pin("3")\n'
    '    j = Joins("2", "3")\n'
    'F1 = F2("F1")'
)
MOUNTED = (
    'X1, X2, X3 = Rail.supply("X1", "X2", "X3", volts="480vac"); PE = Rail.earth("PE")\n'
    + PRIMITIVES
    + "class Blk(Device):\n"
    '    a = Pin("a")\n    b = Pin("b")\n    c = Pin("c")\n'
    '    top = Attach("a", "b", "c", kind="iec-3p-load", plug=True)\n'
    'B1 = Blk("B1")\n'
    'C1 = Contactor("C1").mount(B1).spare("coil")\n'
    'MTR1 = Motor("MTR1").pin(Earth, PE)'
)
A2_1 = 'R1["A2"]'
D1_3 = 'D1["3"]'
LOAD_SIDES = '"2T1", "4T2", "6T3"'
PSU = (
    PRIMITIVES + "class Psu(Device):\n"
    '    inp = Transform("L", "N", default=True)\n'
    '    pos = Source("+")\n'
    '    neg = Source("-", minus=True)\n'
    '    n2 = Pin("-2")\n'
    '    jn = Joins("-", "-2")\n'
    f'PS1 = Psu("PS1")\n{R1}\n{R2}'
)
JOINED = (
    PRIMITIVES + "class Two(Device):\n"
    '    a = Load("1", Return("2"), default=True)\n'
    '    b = Load("4", Return("3"))\n'
    '    same = Joins("2", "3")\n'
)


def returns(relay: str, screw: str) -> str:
    """Return the declaration *relay* with its Return pinned to *screw*."""
    return relay.replace(".spare", f".pin(Return, {screw}).spare")


# Each case: the devices, the rows, what to replace to draw the same circuit
# with no screw, and the wires that the screws move.
Case = tuple[str, str, dict[str, str], set[tuple[str, str]]]
CASES: dict[str, Case] = {
    "a row from the screw of a load": (
        f"{TB}\n{LS1}\n{R1}\n{R2}",
        "with power(P): feed(TB[1])\n"
        "with power(TB[1], ret=N1):\n"
        '    with wire(LS1.no("10")):\n'
        "        load(R1)\n"
        '        with power(R1["A1"]):\n'
        "            load(R2)",
        {'            with power(R1["A1"]):\n                load(R2)': "            load(R2)"},
        {("R1:A1", "R2:A1")},
    ),
    "the input side of a contact": (
        f"{LS1}\n{LS2}\n{R1}\n{R2}",
        "with power(P, ret=N1):\n"
        "    with wire(LS1.no): load(R1)\n"
        'with power(LS1["13"], ret=N1):\n'
        "    with wire(LS2.no): load(R2)",
        {'LS1["13"]': "P"},
        {("LS1:13", "LS2:13")},
    ),
    "rows from a return screw": (
        f"{LS1}\n{R1}\n{R2}",
        "with power(P, ret=N1): load(R1)\n"
        'with power(R1["A2"], ret=P):\n'
        "    with wire(LS1.no): load(R2)",
        {'R1["A2"]': "N1"},
        {("R1:A2", "LS1:13")},
    ),
    "a chain of four, with the feed last and two rows from one screw": (
        f"{R1}\n{R2}\n{R3}\n{R4}",
        'with power(R3["A1"], ret=N1): load(R4)\n'
        'with power(R1["A1"], ret=N1):\n'
        "    load(R2)\n"
        "    load(R3)\n"
        "with power(P, ret=N1): load(R1)",
        {'R3["A1"]': "P", 'R1["A1"]': "P"},
        {("R3:A1", "R4:A1"), ("R1:A1", "R2:A1"), ("R1:A1", "R3:A1"), ("P", "R1:A1")},
    ),
    "a chain back to its own start": (
        f"{R1}\n{R2}\n{R3}",
        "with power(P, ret=N1): load(R1)\n"
        'with power(R1["A1"], ret=N1): load(R2)\n'
        'with power(R2["A1"], ret=N1): load(R3)\n'
        'with power(R3["A1"], ret=N1): load(R1)',
        {'R1["A1"]': "P", 'R2["A1"]': "P", 'R3["A1"]': "P"},
        {("R1:A1", "R2:A1"), ("R2:A1", "R3:A1"), ("R3:A1", "R1:A1")},
    ),
    "a screw, a terminal, and a screw": (
        f"{TB}\n{R1}\n{R2}\n{R3}",
        "with power(P, ret=N1): load(R1)\n"
        'with power(R1["A1"]): feed(TB[1])\n'
        "with power(TB[1], ret=N1): load(R2)\n"
        'with power(R2["A1"], ret=N1): load(R3)',
        {'R1["A1"]': "P", 'R2["A1"]': "TB[1]"},
        {("R1:A1", "TB:1"), ("TB:1", "R2:A1"), ("R2:A1", "R3:A1")},
    ),
    "the load side of a fed part": (
        f'FU1 = Fuse("FU1")\n{R1}\n{R2}',
        'with power(P): feed(FU1)\nwith power(FU1["2"], ret=N1):\n    load(R1)\n    load(R2)',
        {'FU1["2"]': "FU1"},
        {("FU1:2", "R1:A1"), ("FU1:2", "R2:A1")},
    ),
    "reversing contactors": (
        CONTACTORS,
        f"{COILS}with power(X1, X2, X3):\n"
        "    with wire(C1): feed(OL1.poles)\n"
        'with power(C1["1L1", "3L2", "5L3"]):\n'
        "    with wire(C2): feed(OL1.poles)\n"
        "with power(OL1.poles): load(MTR1)",
        {'C1["1L1", "3L2", "5L3"]': "X1, X2, X3"},
        {("C1:1L1", "C2:1L1"), ("C1:3L2", "C2:3L2"), ("C1:5L3", "C2:5L3")},
    ),
    "two phases swapped at the screws": (
        CONTACTORS,
        f"{COILS}with power(X1, X2, X3):\n"
        "    with wire(C1): feed(OL1.poles)\n"
        'with power(C1["5L3", "3L2", "1L1"]):\n'
        "    with wire(C2): feed(OL1.poles)\n"
        "with power(OL1.poles): load(MTR1)",
        {'C1["5L3", "3L2", "1L1"]': "X3, X2, X1"},
        {("C1:5L3", "C2:1L1"), ("C1:3L2", "C2:3L2"), ("C1:1L1", "C2:5L3")},
    ),
    "a terminal among the screws": (
        f"{TB}\n{CONTACTORS}",
        f"{COILS}with power(X1, X2, X3):\n"
        "    with wire(C1): feed(OL1.poles)\n"
        "with power(X2): feed(TB[2])\n"
        'with power((C1["1L1"], TB[2], C1["5L3"])):\n'
        "    with wire(C2): feed(OL1.poles)\n"
        "with power(OL1.poles): load(MTR1)",
        {'(C1["1L1"], TB[2], C1["5L3"])': "X1, TB[2], X3"},
        {("C1:1L1", "C2:1L1"), ("TB:2", "C2:3L2"), ("C1:5L3", "C2:5L3")},
    ),
    "ret= on a screw": (
        f"{R1}\n{R2}\n{R3}",
        'with power(P, ret=R2["A2"]): load(R3)\n'
        'with power(P, ret=R1["A2"]): load(R2)\n'
        "with power(P, ret=N1): load(R1)",
        {'R2["A2"]': "N1", 'R1["A2"]': "N1"},
        {("N1", "R1:A2"), ("R1:A2", "R2:A2"), ("R2:A2", "R3:A2")},
    ),
    "returns that name each other, and one that names a rail": (
        f"{R1}\n{R2}",
        'with power(P, ret=R2["A2"]): load(R1)\n'
        'with power(P, ret=R1["A2"]): load(R2)\n'
        "with power(P, ret=N1): load(R1)",
        {'R2["A2"]': "N1", 'R1["A2"]': "N1"},
        {("N1", "R1:A2"), ("R1:A2", "R2:A2")},
    ),
    "returns that name each other, and a .pin() on a rail": (
        returns(R1, "N1") + "\n" + R2,
        'with power(P, ret=R2["A2"]): load(R1)\nwith power(P, ret=R1["A2"]): load(R2)',
        {'R2["A2"]': "N1", 'R1["A2"]': "N1"},
        {("N1", "R1:A2"), ("R1:A2", "R2:A2")},
    ),
    ".pin() on a screw": (
        R1 + "\n" + returns(R2, 'R1["A2"]'),
        "with power(P, ret=N1): load(R1)\nwith power(P): load(R2)",
        {'R1["A2"]': "N1"},
        {("N1", "R1:A2"), ("R1:A2", "R2:A2")},
    ),
    ".pin() between two screws of one device": (
        'R1 = ControlRelay("R1")\nR1.pin("13", R1["A1"]).pin("14", N1)\n',
        "with power(P, ret=N1): load(R1)",
        {'R1["A1"]': "P"},
        {("R1:A1", "R1:13")},
    ),
    ".pin() of two pins on one screw": (
        f'{R1}\n{COMMONS}\nR5.pin(("1", "2"), {A2_1}).spare("3", "4")',
        "with power(P, ret=N1): load(R1)",
        {A2_1: "N1"},
        {("R1:A2", "R5:1"), ("R1:A2", "R5:2")},
    ),
    "a .pin() in a block with ret=": (
        R1 + "\n" + returns(R2, 'R1["A2"]'),
        "with power(P, ret=N1):\n    load(R1)\n    load(R2)",
        {'R1["A2"]': "N1"},
        {("N1", "R1:A2"), ("R1:A2", "R2:A2")},
    ),
    "a .pin() of a device declared first": (
        R2 + "\n" + returns(R1, 'R2["A2"]'),
        "with power(P, ret=N1): load(R2)\nwith power(P): load(R1)",
        {'R2["A2"]': "N1"},
        {("N1", "R2:A2"), ("R2:A2", "R1:A2")},
    ),
    "pins that a device joins": (
        f'{JOINED}D1 = Two("D1").spare("4")\n{R1}',
        'with power(P, ret=N1): load(D1.a)\nwith power(P, ret=D1["3"]): load(R1)',
        {'D1["3"]': "N1"},
        {("D1:3", "R1:A2")},
    ),
    "supply output": (
        'X1, X2 = Rail.supply("X1", "X2", volts="480vac")\n'
        f'T1 = Transformer("T1", primary="480vac", secondary="24vac")\n{R1}\n{R2}',
        "with power(X1, X2): load(T1)\n"
        'with power(T1["X1"], ret=T1["X2"]): load(R1)\n'
        'with power(R1["A1"], ret=R1["A2"]): load(R2)',
        {'T1["X1"]': "T1.x1", 'T1["X2"]': "T1.x2", 'R1["A1"]': "T1.x1", 'R1["A2"]': "T1.x2"},
        {("T1:X1", "R1:A1"), ("R1:A1", "R2:A1"), ("T1:X2", "R1:A2"), ("R1:A2", "R2:A2")},
    ),
    # ── loops ───────────────────────────────────────────────────────────
    "a loop of returns through a bank": (
        f"{BANK}\n{returns(R1, 'TB.N')}\n{returns(R2, A2_1)}",
        "with power(N1): feed(TB.N)\nwith power(P):\n    load(R1)\n    load(R2)\n"
        'with power(R2["A2"]): feed(TB.N)',
        {A2_1: "TB.N", 'with power(R2["A2"]): feed(TB.N)': ""},
        {("R1:A2", "R2:A2"), ("R2:A2", "TB:3")},
    ),
    "a loop of ret= through a bank": (
        f"{BANK}\n{R1}\n{R2}",
        "with power(N1): feed(TB.N)\nwith power(P, ret=TB.N): load(R1)\n"
        f"with power(P, ret={A2_1}): load(R2)\n"
        'with power(R2["A2"]): feed(TB.N)',
        {A2_1: "TB.N", 'with power(R2["A2"]): feed(TB.N)': ""},
        {("R1:A2", "R2:A2"), ("R2:A2", "TB:3")},
    ),
    "a loop of coils through a bank": (
        f"{BANK}\n{R1}\n{R2}",
        "with power(P): feed(TB.N)\nwith power(TB.N, ret=N1): load(R1)\n"
        'with power(R1["A1"], ret=N1): load(R2)\nwith power(R2["A1"]): feed(TB.N)',
        {'R1["A1"]': "TB.N", 'with power(R2["A1"]): feed(TB.N)': ""},
        {("R1:A1", "R2:A1"), ("R2:A1", "TB:3")},
    ),
    "a loop of contacts through a terminal": (
        f"{TB}\n{LS1}\n{LS2}\n{R1}\n{R2}",
        "with power(P): feed(TB[1])\nwith power(TB[1], ret=N1):\n    with wire(LS1.no): load(R1)\n"
        'with power(LS1["13"], ret=N1):\n    with wire(LS2.no): load(R2)\n'
        'with power(LS2["13"]): feed(TB[1])',
        {'LS1["13"]': "TB[1]", 'with power(LS2["13"]): feed(TB[1])': ""},
        {("LS1:13", "LS2:13"), ("LS2:13", "TB:1")},
    ),
    "a loop through two terminals": (
        f"{TB}\n{R1}\n{R2}",
        "with power(P): feed(TB[1])\nwith power(TB[1], ret=N1): load(R1)\n"
        'with power(R1["A1"]): feed(TB[2])\nwith power(TB[2], ret=N1): load(R2)\n'
        'with power(R2["A1"]): feed(TB[1])',
        {'R1["A1"]': "TB[1]", 'R2["A1"]': "TB[2]"},
        {("R1:A1", "TB:2"), ("R2:A1", "TB:1")},
    ),
    "a row and a .pin() in one loop": (
        f'{R1}\n{R2}\nR1.pin("A1", R2["A1"])',
        'with power(P, ret=N1): load(R1)\nwith power(R1["A1"], ret=N1): load(R2)',
        {'R2["A1"]': "P", 'R1["A1"]': "P"},
        {("P", "R1:A1"), ("R1:A1", "R2:A1")},
    ),
    "three rows in a loop that a .pin() feeds": (
        f'{R1}\n{R2}\n{R3}\nR1.pin("A1", P)',
        'with power(R1["A1"], ret=N1): load(R2)\nwith power(R2["A1"], ret=N1): load(R3)\n'
        'with power(R3["A1"], ret=N1): load(R1)',
        {f'R{n}["A1"]': "P" for n in (1, 2, 3)},
        {("P", "R1:A1"), ("R1:A1", "R2:A1"), ("R2:A1", "R3:A1"), ("R3:A1", "R1:A1")},
    ),
    "three .pin()s in a loop that a ret= feeds": (
        f'{R1}\n{R2}\n{R3}\nR3.pin(Return, R2["A2"])\nR2.pin(Return, {A2_1})\n'
        'R1.pin(Return, R3["A2"])',
        "with power(P, ret=N1): load(R1)\nwith power(P):\n    load(R2)\n    load(R3)",
        {f'R{n}["A2"]': "N1" for n in (1, 2, 3)},
        {("N1", "R1:A2"), ("R1:A2", "R2:A2"), ("R2:A2", "R3:A2"), ("R3:A2", "R1:A2")},
    ),
    "a ret= and a .pin() in one loop": (
        f"{R1}\n{returns(R2, A2_1)}",
        'with power(P, ret=N1): load(R1)\nwith power(P, ret=R2["A2"]): load(R1)\n'
        "with power(P): load(R2)",
        {A2_1: "N1", 'R2["A2"]': "N1"},
        {("N1", "R1:A2"), ("R1:A2", "R2:A2")},
    ),
    "two coils pinned to each other in a block with ret=": (
        f'{R1}\n{R2}\nR2.pin(Return, {A2_1})\nR1.pin(Return, R2["A2"])',
        "with power(P, ret=N1):\n    load(R1)\n    load(R2)",
        {A2_1: "N1", 'R2["A2"]': "N1"},
        {("R1:A2", "R2:A2")},
    ),
    "two rings of ret=, and one starts from the other": (
        f"{R1}\n{R2}\n{R3}\n{R4}",
        "".join(
            f"with power(P, ret={ret}): load(R{n})\n"
            for n, ret in (
                (1, 'R2["A2"]'),
                (2, A2_1),
                (1, "N1"),
                (3, 'R4["A2"]'),
                (4, 'R3["A2"]'),
                (3, A2_1),
                (4, "N1"),
            )
        ),
        {f'R{n}["A2"]': "N1" for n in (1, 2, 3, 4)},
        {("N1", "R1:A2"), ("R1:A2", "R2:A2")},
    ),
    "a jumpered run in a loop": (
        f'{R1}\n{COMMONS}\nR5.pin("1..4", {A2_1}, jumpered=True)\nR1.pin(Return, R5["2"])',
        "with power(P, ret=N1): load(R1)",
        {A2_1: "N1", 'R5["2"]': "N1"},
        {("N1", "R1:A2"), ("R1:A2", "R5:1"), ("R5:2", "R1:A2")},
    ),
    "two jumpered runs pinned to each other, and each has a ret=": (
        f"{LOW_5}\n{LOW_6}\n{RING_LOW}",
        "with power(P, ret=N1):\n    load(R5.coil[1])\n    load(R6.coil[1])",
        {'R6["4"]': "N1", 'R5["4"]': "N1"},
        {("R6:4", "R5:1"), ("R5:4", "R6:1")},
    ),
    "two jumpered runs pinned to each other, and one has a ret=": (
        f"{LOW_5}\n{LOW_6}\n{RING_LOW}",
        "with power(P, ret=N1): load(R5.coil[1])\nwith power(P): load(R6.coil[1])",
        {'R6["4"]': "N1", 'R5["4"]': "N1"},
        {("N1", "R5:1"), ("R6:4", "R5:1"), ("R5:4", "R6:1")},
    ),
    "a loop of two returns through a jumpered run that a ret= feeds": (
        f'{LOW_5}\n{R1}\n{R2}\nR5.pin("1..4", {A2_1}, jumpered=True)\n'
        f'R2.pin(Return, R5["4"])\nR1.pin(Return, R2["A2"])',
        "with power(P, ret=N1): load(R5.coil[1])\nwith power(P):\n    load(R1)\n    load(R2)",
        {A2_1: "N1", 'R5["4"]': "N1", 'R2["A2"]': "N1"},
        {("N1", "R5:1"), ("R1:A2", "R5:1"), ("R5:4", "R2:A2"), ("R2:A2", "R1:A2")},
    ),
    "a loop through a jumpered run that a ret= feeds": (
        f'{LOW_5}\n{R1}\nR5.pin("1..4", {A2_1}, jumpered=True)\nR1.pin(Return, R5["2"])',
        "with power(P, ret=N1): load(R5.coil[1])\nwith power(P): load(R1)",
        {A2_1: "N1", 'R5["2"]': "N1"},
        {("N1", "R5:1"), ("R1:A2", "R5:1"), ("R5:2", "R1:A2")},
    ),
    "two jumpered runs pinned to each other, and a row feeds one pin": (
        f"{HIGH_5}\n{HIGH_6}\n{R1}\n{R2}\n"
        'R5.pin("13..16", R6["16"], jumpered=True)\nR6.pin("13..16", R5["16"], jumpered=True)',
        "with power(P, ret=N1):\n    with wire(R5.ch[1]): load(R1)\n"
        'with power(R5["16"], ret=N1):\n    with wire(R6.ch[1]): load(R2)',
        {'R6["16"]': "P", 'R5["16"]': "P"},
        {("P", "R5:13"), ("R6:16", "R5:13"), ("R5:16", "R6:13")},
    ),
    # The wire of the run leads back to the run, and the circuit comes to another pin.
    "two jumpered runs pinned to each other, and a row feeds the second pin": (
        f"{CHANNEL_2}\n{HIGH_6}\n{R1}\n{R2}\n{RING_HIGH}",
        "with power(P, ret=N1):\n    with wire(R5.ch[2]): load(R1)\n"
        'with power(R5["16"], ret=N1):\n    with wire(R6.ch[1]): load(R2)',
        {'R6["16"]': "P", 'R5["16"]': "P"},
        {("P", "R5:14"), ("R6:16", "R5:13"), ("R5:16", "R6:13")},
    ),
    "two jumpered runs pinned to each other, and a ret= at each": (
        f"{LOW_5}\n{LOW_6}\n{RING_LOW}",
        "with power(P, ret=N1): load(R5.coil[1])\nwith power(P, ret=N1): load(R6.coil[1])",
        {'R6["4"]': "N1", 'R5["4"]': "N1"},
        {("R6:4", "R5:1"), ("R5:4", "R6:1")},
    ),
    "two jumpered runs pinned to each other, and a row at the last pin of each": (
        f"{CHANNEL_4}\n{CHANNEL_4.replace('R5', 'R6')}\n{R1}\n{R2}\n{RING_HIGH}",
        "with power(P, ret=N1):\n    with wire(R5.ch[4]): load(R1)\n"
        "with power(P, ret=N1):\n    with wire(R6.ch[4]): load(R2)",
        {'R6["16"]': "P", 'R5["16"]': "P"},
        {("P", "R5:16"), ("R6:16", "R5:13"), ("R5:16", "R6:13")},
    ),
    "a row feeds the second pin of a run in a loop": (
        f"{CHANNEL_2}\n{R1}\n{R2}\n{RUN_HIGH}",
        ROW_2 + FROM_16,
        {'R1["A1"]': "P", 'R5["16"]': "P"},
        {("P", "R5:14"), ("R1:A1", "R5:13"), ("R5:16", "R1:A1")},
    ),
    "a loop leaves from the pin that the row feeds": (
        f"{CHANNEL_2}\n{R1}\n{R2}\n{RUN_HIGH}",
        ROW_2 + FROM_14,
        {'R1["A1"]': "P", 'R5["14"]': "P"},
        {("P", "R5:14"), ("R1:A1", "R5:13"), ("R5:14", "R1:A1")},
    ),
    "a fed part feeds the second pin of a run in a loop": (
        f'F1 = Fuse("F1")\n{CHANNEL_2}\n{R1}\n{R2}\n{RUN_HIGH}',
        f"with power(P): feed(F1)\n{FROM_14}\n" + ROW_2.replace("power(P", "power(F1"),
        {'R5["14"]': "F1"},
        {("F1:2", "R5:14"), ("R1:A1", "R5:13"), ("R5:14", "R1:A1")},
    ),
    "a bank in a loop through a jumpered run": (
        f'{BANK}\n{CHANNEL_2}\n{R2}\nR5.pin("13..16", TB.P, jumpered=True)',
        ROW_2 + 'with power(R5["14"]): feed(TB.P)',
        {'R5["14"]': "P"},
        {("P", "R5:14"), ("R5:14", "TB:1"), ("TB:1", "R5:13")},
    ),
    "a terminal in a loop through a jumpered run": (
        f"{TB}\n{CHANNEL_2}\n{R1}\n{R2}\n{RUN_HIGH}",
        ROW_2 + 'with power(R5["14"]): feed(TB[1])\nwith power(TB[1], ret=N1): load(R1)',
        {'R1["A1"]': "P", 'R5["14"]': "P"},
        {("P", "R5:14"), ("R5:14", "TB:1"), ("TB:1", "R1:A1"), ("R1:A1", "R5:13")},
    ),
    "a .pin() feeds the second pin of a run in a loop": (
        f'{LOW_5}\n{R1}\n{RUN_LOW}\nR5.pin("2", N1)\nR1.pin(Return, R5["4"])',
        "with power(P):\n    load(R5.coil[1])\n    load(R1)",
        {A2_1: "N1", 'R5["4"]': "N1"},
        {("N1", "R5:2"), ("R1:A2", "R5:1"), ("R5:4", "R1:A2")},
    ),
    "a loop leaves from the pin that a .pin() feeds": (
        f'{LOW_5}\n{R1}\n{RUN_LOW}\nR5.pin("2", N1)\nR1.pin(Return, R5["2"])',
        "with power(P):\n    load(R5.coil[1])\n    load(R1)",
        {A2_1: "N1", 'R5["2"]': "N1"},
        {("N1", "R5:2"), ("R1:A2", "R5:1"), ("R5:2", "R1:A2")},
    ),
    # ── screws that a device joins ──────────────────────────────────────
    "a .pin() to the second of two joined screws": (
        f'{JOINED}D1 = Two("D1").spare("4")\n{returns(R2, D1_3)}',
        "with power(P, ret=N1):\n    load(D1.a)\n    load(R2)",
        {D1_3: "N1"},
        {("N1", "D1:2"), ("D1:3", "R2:A2")},
    ),
    "a terminal fed from the second of two joined screws": (
        f'{TB}\n{JOINED}D1 = Two("D1").spare("4")\n{returns(R2, "TB[1]")}',
        f"with power(P, ret=N1):\n    load(D1.a)\n    load(R2)\nwith power({D1_3}): feed(TB[1])",
        {D1_3: "N1"},
        {("D1:3", "TB:1"), ("TB:1", "R2:A2")},
    ),
    "two ret=, one on a joined screw": (
        f'{JOINED}D1 = Two("D1").spare("4")\n{R2}',
        f"with power(P, ret=N1):\n    load(D1.a)\n    load(R2)\nwith power(P, ret={D1_3}): load(R2)",
        {D1_3: "N1"},
        {("N1", "D1:2")},
    ),
    "two joined screws pinned to each other": (
        f'{JOINED}D1 = Two("D1").spare("4")\nD1.pin("3", D1["2"])',
        "with power(P, ret=N1): load(D1.a)",
        {'D1["2"]': "N1"},
        {("N1", "D1:2")},
    ),
    "a ring of joined screws, and each has its own ret=": (
        f'{JOINED}D1 = Two("D1").spare("4")\nD2 = Two("D2").spare("4")\n'
        'D1.pin("3", D2["3"])\nD2.pin("2", D1["3"])',
        "with power(P, ret=N1):\n    load(D1.a)\n    load(D2.a)",
        {'D2["3"]': "N1", 'D1["3"]': "N1"},
        {("D1:3", "D2:2"), ("D2:3", "D1:3")},
    ),
    "rows from both minus screws of a supply": (
        PSU,
        "with power(P, N1): load(PS1)\n"
        'with power(PS1["+"], ret=PS1["-"]): load(R1)\n'
        'with power(PS1["+"], ret=PS1["-2"]): load(R2)',
        {'PS1["+"]': "PS1.pos", 'PS1["-"]': "PS1.neg", 'PS1["-2"]': "PS1.neg"},
        {("PS1:-", "R1:A2"), ("PS1:-2", "R2:A2")},
    ),
    "rows from only the second minus screw of a supply": (
        PSU.replace(f"\n{R2}", ""),
        'with power(P, N1): load(PS1)\nwith power(PS1["+"], ret=PS1["-2"]): load(R1)',
        {'PS1["+"]': "PS1.pos", 'PS1["-2"]': "PS1.neg"},
        {("PS1:-2", "R1:A2")},
    ),
    "a second minus screw that is a Source too": (
        PSU.replace(f"\n{R2}", "").replace('n2 = Pin("-2")', 'neg2 = Source("-2", minus=True)'),
        'with power(P, N1): load(PS1)\nwith power(PS1["+"], ret=PS1["-2"]): load(R1)',
        {'PS1["+"]': "PS1.pos", 'PS1["-2"]': "PS1.neg2"},
        {("PS1:-2", "R1:A2")},
    ),
    "a bank fed from both minus screws of a supply": (
        f"{BANK}\n" + PSU.replace(f"\n{R2}", ""),
        'with power(P, N1): load(PS1)\nwith power(PS1["-"]): feed(TB.N)\n'
        'with power(PS1["-2"]): feed(TB.N)\nwith power(PS1.pos, ret=TB.N): load(R1)',
        {'PS1["-"]': "PS1.neg", 'PS1["-2"]': "PS1.neg"},
        {("PS1:-", "TB:2"), ("PS1:-2", "TB:3")},
    ),
    "a .pin() to the second minus screw, in a block with ret=": (
        PSU.replace(f"\n{R2}", "") + '\nR1.pin(Return, PS1["-2"])',
        "with power(P, N1): load(PS1)\nwith power(PS1.pos, ret=PS1.neg): load(R1)",
        {'PS1["-2"]': "PS1.neg"},
        {("PS1:-2", "R1:A2")},
    ),
    # ── fed parts and earth ─────────────────────────────────────────────
    "both load sides of a changeover contact": (
        PRIMITIVES + "class FormC(Device):\n"
        '    coil = Load("A1", Return("A2"), default=True)\n'
        '    contact = Contact(no=("11", "14"), nc=("11", "12"))\n'
        f'K1 = FormC("K1")\n{R1}\n{R2}',
        "with power(P, ret=N1): load(K1.coil)\nwith power(P): feed(K1.contact.no)\n"
        'with power(K1["14"], ret=N1): load(R1)\nwith power(K1["12"], ret=N1): load(R2)',
        {'K1["14"]': "K1.contact.no", 'K1["12"]': "K1.contact.nc"},
        {("K1:14", "R1:A1"), ("K1:12", "R2:A1")},
    ),
    "the load sides of a three-pole contactor": (
        CONTACTORS.replace('OL1 = Overload("OL1").spare("trip")\n', ""),
        f"{COILS}with power(X1, X2, X3): feed(C1.poles)\n"
        f"with power(C1[{LOAD_SIDES}]): feed(C2.poles)\n"
        f"with power(C2[{LOAD_SIDES}]): load(MTR1)",
        {f"C1[{LOAD_SIDES}]": "C1.poles", f"C2[{LOAD_SIDES}]": "C2.poles"},
        {("C1:2T1", "C2:1L1"), ("C1:4T2", "C2:3L2"), ("C1:6T3", "C2:5L3"), ("C2:2T1", "MTR1:T1")},
    ),
    "the second load screw of a fuse": (
        f"{JOINED_FUSE}\n{R1}",
        'with power(P): feed(F1)\nwith power(F1["3"], ret=N1): load(R1)',
        {'F1["3"]': "F1"},
        {("F1:3", "R1:A1")},
    ),
    "two fuses in a row, from their second load screws": (
        f'{JOINED_FUSE}\nF3 = F2("F3")\n{R1}',
        'with power(P): feed(F1)\nwith power(F1["3"]): feed(F3)\n'
        'with power(F3["3"], ret=N1): load(R1)',
        {'F1["3"]': "F1", 'F3["3"]': "F3"},
        {("F1:3", "F3:1"), ("F3:3", "R1:A1")},
    ),
    # B1's pins are plugs in C1's load screws. A mounted plug pin carries no wire, so the
    # wires that the row draws from B1 land on those screws.
    "a block mounted on the load side of a contactor": (
        MOUNTED,
        'with power(X1, X2, X3): feed(C1.poles)\nwith power(B1["a", "b", "c"]): load(MTR1)',
        {'B1["a", "b", "c"]': "C1.poles"},
        {("C1:2T1", "MTR1:T1"), ("C1:4T2", "MTR1:T2"), ("C1:6T3", "MTR1:T3")},
    ),
    "the second screw of both sides of a changeover contact": (
        PRIMITIVES + "class FormC(Device):\n"
        '    coil = Load("A1", Return("A2"), default=True)\n'
        '    contact = Contact(no=("11", "14"), nc=("11", "12"))\n'
        '    x = Pin("12b")\n    jx = Joins("12", "12b")\n'
        '    y = Pin("14b")\n    jy = Joins("14", "14b")\n'
        f'K1 = FormC("K1")\n{R1}\n{R2}',
        "with power(P, ret=N1): load(K1.coil)\nwith power(P): feed(K1.contact.no)\n"
        'with power(K1["12b"], ret=N1): load(R1)\nwith power(K1["14b"], ret=N1): load(R2)',
        {'K1["12b"]': "K1.contact.nc", 'K1["14b"]': "K1.contact.no"},
        {("K1:12b", "R1:A1"), ("K1:14b", "R2:A1")},
    ),
    "0 V bonded to the earth screw of its supply": (
        f'PE = Rail.earth("PE")\nPS1 = PowerSupply("PS1", phases=3).pin(Earth, PE)\n{R1}\n'
        'PS1.pin("-", PS1["PE"])',
        "with power(P, N1, N2): load(PS1)\nwith power(PS1.pos, ret=PS1.neg): load(R1)",
        {'PS1["PE"]': "PE"},
        {("PS1:PE", "PS1:-")},
    ),
}
GOOD = {name: panel(devices, sheet) for name, (devices, sheet, _, _) in CASES.items()}


def points(built: BuiltProject) -> set[tuple[Any, ...]]:
    """Return the name, the origin of the name and the pins of each point."""
    return {(p.name, p.origin, frozenset(p.pins)) for p in built.points}


# The drawings leave out the NC contacts that the interlock asks for. The build
# also says that a bond is there, and what a jumper leaves out.
# Some drawings bring three wires to one screw.
ALLOWED = {
    **dict.fromkeys(
        (
            "a chain of four, with the feed last and two rows from one screw",
            "a chain back to its own start",
            ".pin() of two pins on one screw",
            "three .pin()s in a loop that a ret= feeds",
            "two rings of ret=, and one starts from the other",
            "a jumpered run in a loop",
        ),
        ("screw-full",),
    ),
    "three rows in a loop that a .pin() feeds": ("screw-full", "pin-fed-twice"),
    # Both contactors of these drawings bring X1, X2 and X3 to the motor in that order.
    "reversing contactors": ("interlock-not-in-series", "same-rotation"),
    "two phases swapped at the screws": ("interlock-not-in-series",),
    "a terminal among the screws": ("interlock-not-in-series", "same-rotation"),
    "the load sides of a three-pole contactor": ("interlock-not-in-series",),
    # In the first, a row repeats the .pin() the other way round, and ferrule warns although the pin
    # has one feed. In the second, a row and a .pin() feed one pin from two places.
    **dict.fromkeys(
        (
            "a row and a .pin() in one loop",
            "two jumpered runs pinned to each other, and a row feeds one pin",
        ),
        ("pin-fed-twice",),
    ),
    # N2 is the 0 V of another supply than P and N1.
    "0 V bonded to the earth screw of its supply": ("earth-bond", "supplies-apart"),
    # The contact of R1 is on P, which its coil shares, and on N1.
    ".pin() between two screws of one device": ("short-when-closed",),
}


@pytest.mark.parametrize("name", CASES)
def test_the_wire_leaves_the_named_screw(tmp_path: Path, name: str) -> None:
    _, sheet, _, moved = CASES[name]
    _, built = build_text(tmp_path, GOOD[name], "panel.py")
    ends = {frozenset((start, end)) for start, end, _ in wires(built)}
    assert {frozenset(pair) for pair in moved} <= ends, wires(built)
    assert not [f for f in without_ratings(built.findings) if f.code not in ALLOWED.get(name, ())]


@pytest.mark.parametrize("name", CASES)
def test_the_points_are_those_of_the_drawing_without_screws(tmp_path: Path, name: str) -> None:
    text = GOOD[name]
    _, built = build_any(tmp_path, text)
    for old, new in CASES[name][2].items():
        assert old in text
        text = text.replace(old, new)
    _, plain = build_any(tmp_path, text)
    assert points(built) == points(plain)
    # The wires start at other screws, so other screws can be full. Two rows that differ in the
    # screw alone are one row in the plain drawing. A row and a .pin() that start at two screws of
    # one point feed a pin twice, and in the plain drawing they share a wire.
    changed = {"screw-full", "row-twice", "pin-fed-twice"}
    assert "row-twice" not in dict(codes(built))
    kept = [[code for code, _ in codes(b) if code not in changed] for b in (built, plain)]
    assert kept[0] == kept[1]


@pytest.mark.parametrize("name", CASES)
def test_the_wires_reach_every_pin_of_a_point(tmp_path: Path, name: str) -> None:
    path = tmp_path / "panel.py"
    path.write_text(GOOD[name], encoding="utf-8")
    project = ferrule.record(path)
    model = resolve(project, collect(project), read_lock(None))
    inside = ("mount", "jumper", "join", "bar", "link", "supply")
    pairs = [(w.connection.a, w.connection.b) for w in model.wires]
    pairs += [(c.a, c.b) for c in model.connections if c.kind in inside]
    place = groups(pairs)
    for point in model.points:
        assert len({place(node) for node in point.nodes}) == 1, [model.text(n) for n in point.nodes]


@pytest.mark.parametrize("name", CASES)
def test_the_lock_changes_nothing(tmp_path: Path, name: str) -> None:
    path, first = build_any(tmp_path, GOOD[name])
    ferrule.write_lock(first)
    again = ferrule.build(ferrule.record(path))
    assert wires(again) == wires(first)
    assert codes(again) == codes(first)


def test_the_example_lists_its_wires(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, GOOD["a row from the screw of a load"], "panel.py")
    assert wires(built) == {
        ("P", "TB:1", "P"),
        ("TB:1", "LS1:13", "P"),
        ("LS1:14", "R1:A1", "10"),
        ("R1:A1", "R2:A1", "10"),
        ("N1", "R1:A2", "N1"),
        ("N1", "R2:A2", "N1"),
    }


def test_a_jumpered_run_starts_at_a_screw(tmp_path: Path) -> None:
    text = panel(
        f'{R1}\nR5 = RelayModule("R5")\nR5.pin(("13", "14"), R1["A1"], jumpered=True)',
        "with power(P, ret=N1): load(R1)",
    )
    _, built = build_any(tmp_path, text)
    starts = {
        str(end)
        for w in built.wires
        for end in (w.start, w.end)
        if "R1:A1" in (str(w.start), str(w.end))
    }
    assert "R5:13" in starts and "R5:14" not in starts


# ── findings ────────────────────────────────────────────────────────────

# Each case: the drawing, the code, the line, the text under the caret and the label.
MISTAKES: dict[str, tuple[str, str, int, str, str]] = {
    "nothing reaches the screw": (
        panel(
            f"{R1}\n{R2}",
            'with power(R1["A1"], ret=N1): load(R2)\nwith power(R1["A2"], ret=N1): load(R2)',
        ),
        "not-fed",
        9,
        'R1["A1"]',
        'nothing else connects R1["A1"]',
    ),
    "the screws are only wired to each other": (
        panel(
            f"{R1}\n{R2}",
            'with power(R1["A1"], ret=N1): load(R2)\nwith power(R2["A1"], ret=N1): load(R1)',
        ),
        "not-fed",
        9,
        'R1["A1"]',
        'the wires from R1["A1"] lead back to it, and nothing else connects it',
    ),
    "the load side of a contact that only a .pin() feeds": (
        panel(f'{LS1}\nLS1.pin("13", P)\n{R1}', 'with power(LS1["14"], ret=N1): load(R1)'),
        "not-fed",
        10,
        'LS1["14"]',
        'nothing else connects LS1["14"]',
    ),
    "fed parts in a ring": (
        panel(
            f'FU1 = Fuse("FU1")\nFU2 = Fuse("FU2")\n{R1}',
            'with power(FU1["2"], ret=N1):\n    feed(FU2)\n    load(R1)\n'
            'with power(FU2["2"]): feed(FU1)',
        ),
        "not-fed",
        10,
        "",
        "",
    ),
    "fed parts in a ring, and only one screw": (
        panel(
            f'FU1 = Fuse("FU1")\nFU2 = Fuse("FU2")\n{R1}',
            'with power(FU1["2"], ret=N1):\n    feed(FU2)\n    load(R1)\nwith power(FU2): feed(FU1)',
        ),
        "not-fed",
        10,
        "",
        "",
    ),
    "a fed part that feeds itself through the screw of a load": (
        panel(
            f'FU1 = Fuse("FU1")\n{R1}',
            'with power(FU1, ret=N1): load(R1)\nwith power(R1["A1"]): feed(FU1)',
        ),
        "not-fed",
        9,
        "",
        "",
    ),
    "fed parts in a ring, from their second load screws": (
        panel(
            f'{JOINED_FUSE}\nF3 = F2("F3")\n{R1}',
            'with power(F1["3"], ret=N1):\n    feed(F3)\n    load(R1)\n'
            'with power(F3["3"]): feed(F1)',
        ),
        "not-fed",
        16,
        "",
        "",
    ),
    "fed contactors in a ring, one from the block mounted on it": (
        panel(
            f'{MOUNTED}\nC2 = Contactor("C2").spare("coil")',
            'with power(B1["a", "b", "c"]):\n    feed(C2.poles)\n    load(MTR1)\n'
            f"with power(C2[{LOAD_SIDES}]): feed(C1.poles)",
        ),
        "not-fed",
        19,
        "",
        "",
    ),
    "a jumpered run in a loop, and a row on another rail": (
        panel(
            f"{HIGH_TWO}\n{R1}\n{R2}\n{R3}\n"
            'R5.pin("13..16", R1["A1"], jumpered=True)\nR1.pin("A1", R5["16"])',
            "with power(P, ret=N1):\n    with wire(R5.ch[1]): load(R2)\n"
            "with power(N2, ret=N1):\n    with wire(R5.ch[2]): load(R3)\n"
            "with power(P, ret=N1): load(R1)",
        ),
        "linked-apart",
        12,
        "",
        "",
    ),
    "two screws pinned to each other": (
        panel(
            f'{R1}\n{R2}\nR1.pin(Return, R2["A2"])\nR2.pin(Return, R1["A2"])',
            "with power(P):\n    load(R1)\n    load(R2)",
        ),
        "not-fed",
        8,
        'R2["A2"]',
        'the wires from R2["A2"] lead back to it, and nothing else connects it',
    ),
    "a screw pinned to itself": (
        panel(f'{R1}\nR1.pin(Return, R1["A2"])', "with power(P): load(R1)"),
        "pin-target",
        7,
        'R1["A2"]',
        "pins R1:A2 to itself",
    ),
    "two .pin()s that disagree": (
        panel(
            f'{R1}\n{R2}\nR2.pin("A2", R1["A2"])\nR2.pin("A2", N2)',
            "with power(P, ret=N1): load(R1)\nwith power(P): load(R2)",
        ),
        "pin-two-points",
        8,
        "",
        "",
    ),
    "a row and a .pin() that disagree": (
        panel(
            f'{R1}\n{R2}\nR2.pin("A1", R1["A2"])',
            "with power(P, ret=N1):\n    load(R1)\n    load(R2)",
        ),
        "pin-two-points",
        8,
        "",
        "R2:A1 is already on P",
    ),
    "two circuits from screws to one terminal": (
        panel(
            f"{TB}\n{R1}\n{R2}\n{R3}",
            "with power(P, ret=N1): load(R1)\nwith power(N2, ret=N1): load(R2)\n"
            'with power(R1["A1"]): feed(TB[1])\nwith power(R2["A1"]): feed(TB[1])\n'
            "with power(TB[1], ret=N1): load(R3)",
        ),
        "rows-joined",
        13,
        "",
        "These lines come from N2 and P, and TB:1 would connect them.",
    ),
    "returns that name each other and two rails": (
        panel(
            f"{R1}\n{R2}",
            'with power(P, ret=R2["A2"]): load(R1)\nwith power(P, ret=R1["A2"]): load(R2)\n'
            "with power(P, ret=N1): load(R1)\nwith power(P, ret=N2): load(R2)",
        ),
        "ret-two-points",
        9,
        "",
        "",
    ),
    "a return to a screw whose own ret= is in conflict": (
        panel(
            f"{R1}\n{R2}",
            "with power(P, ret=N1): load(R1)\nwith power(P, ret=N2): load(R1)\n"
            'with power(P, ret=R1["A2"]): load(R2)',
        ),
        "ret-two-points",
        9,
        "",
        "ret= puts R1:A2 on N1 in one power() and on N2 in another",
    ),
    "a screw that ret= names alone": (
        panel(f"{R1}\n{R2}", 'with power(P, ret=R1["A2"]): load(R2)'),
        "not-fed",
        9,
        'R1["A2"]',
        'nothing else connects R1["A2"]',
    ),
    "a screw in a wire header": (
        panel(f"{LS1}\n{R1}", 'with power(P, ret=N1):\n    with wire(LS1["13"]): load(R1)'),
        "bad-item",
        10,
        'LS1["13"]',
        "a screw, and only power(), ret= and .pin() accept a screw",
    ),
    "a screw in an Or": (
        panel(
            f"{LS1}\n{LS2}\n{R1}",
            'with power(P, ret=N1):\n    with wire(Or(LS1["13"], LS2.no)): load(R1)',
        ),
        "bad-item",
        11,
        'LS1["13"]',
        "a screw, and only power(), ret= and .pin() accept a screw",
    ),
    "a screw in load()": (
        panel(R1, 'with power(P, ret=N1): load(R1["A1"])'),
        "bad-item",
        8,
        'R1["A1"]',
        "a screw, and only power(), ret= and .pin() accept a screw",
    ),
    "a screw in sense()": (
        panel(R1, 'with power(P, ret=N1): sense(R1["A1"])'),
        "bad-item",
        8,
        'R1["A1"]',
        "a screw, and only power(), ret= and .pin() accept a screw",
    ),
    "a screw in feed()": (
        panel(R1, 'with power(P, ret=N1): feed(R1["A1"])'),
        "bad-item",
        8,
        'R1["A1"]',
        "a screw, and only power(), ret= and .pin() accept a screw",
    ),
    ".nc on a screw": (
        panel(f"{R1}\n{R2}", 'with power(R1["A1"].nc, ret=N1): load(R2)'),
        "nc-point",
        9,
        'R1["A1"].nc',
        'R1["A1"] is a device screw, not a contact',
    ),
    "a number on a screw": (
        panel(f"{R1}\n{R2}", 'with power(R1["A1"]("5"), ret=N1): load(R2)'),
        "label-point",
        9,
        "",
        "wire number on a device screw",
    ),
    "a screw named for two lines": (
        panel(
            CONTACTORS,
            f"{COILS}with power(X1, X2, X3):\n    with wire(C1): feed(OL1.poles)\n"
            'with power(C1["1L1", "1L1", "5L3"]):\n    with wire(C2): feed(OL1.poles)\n'
            "with power(OL1.poles): load(MTR1)",
        ),
        "line-count",
        18,
        "",
        'names C1["1L1"] for more than one line',
    ),
}
MISTAKE_TEXTS = {name: case[0] for name, case in MISTAKES.items()}


@pytest.mark.parametrize("name", MISTAKES)
def test_a_mistake_with_a_screw_is_a_finding(tmp_path: Path, name: str) -> None:
    text, code, line, caret, label = MISTAKES[name]
    path, built = build_any(tmp_path, text)
    finding = found(built.findings, code, path, line)
    assert finding.hint
    if caret:
        assert caret_text(finding) == caret
    if label:
        assert label in finding.message


FULL = (
    "with power(P): feed({at})\n"
    "with power({at}, ret=N1): load(R1)\n"
    "with power({r1}, ret=N1): load(R2)\n"
    "with power({r2}, ret=N1): load(R3)"
)


@pytest.mark.parametrize(
    ("part", "at", "code"),
    [
        ("T=Terminals(4)", "TB[1]", "terminal-full"),
        ("P=Bank(1)", "TB.P", "strip-too-small"),
    ],
)
def test_a_chain_of_screws_leaves_room_on_the_terminal(
    tmp_path: Path, part: str, at: str, code: str
) -> None:
    devices = f'TB = Strip("TB", {part})\n{R1}\n{R2}\n{R3}'
    _, full = build_any(tmp_path, panel(devices, FULL.format(at=at, r1=at, r2=at)))
    assert [f.code for f in full.findings] == [code]
    chain = FULL.format(at=at, r1='R1["A1"]', r2='R2["A1"]')
    _, built = build_any(tmp_path, panel(devices, chain))
    assert not built.findings


def test_the_hint_names_the_part_to_feed(tmp_path: Path) -> None:
    text = MISTAKE_TEXTS["the load side of a contact that only a .pin() feeds"]
    path, built = build_any(tmp_path, text)
    hint = found(built.findings, "not-fed", path, 10).hint
    assert hint == "end a row on the part with feed(LS1.no)"


CB1 = 'CB1 = Breaker("CB1", poles=1)'
FROM_CB1 = 'R2.pin("A1", CB1["1"]).pin("A2", N1)'
LOAD_R1 = "with power(P, ret=N1): load(R1)"
# Each case: the devices, the rows, and the .pin() that feeds the load side. A wire to R2 starts
# at the line side of the pole.
BACKWARD = {
    "a rail": (CB1, "", 'CB1.pin("2", P)'),
    "a terminal": (f"{CB1}\n{TB}", "with power(P): feed(TB[1])", 'CB1.pin("2", TB[1])'),
    "a bank": (f"{CB1}\n{BANK}", "with power(P): feed(TB.P)", 'CB1.pin("2", TB.P)'),
    "a supply": (
        f'{CB1}\nPS1 = PowerSupply("PS1", volts_out="24vdc")',
        "",
        'CB1.pin("2", PS1.pos)',
    ),
    "a supply with a name": (
        f'{CB1}\nPS1 = PowerSupply("PS1", volts_out="24vdc")\nX = PS1.pos("24V")',
        "",
        'CB1.pin("2", X)',
    ),
    "three poles": (
        'CB1 = Breaker("CB1", poles=3)',
        "",
        'CB1.pin({"2": P, "4": P, "6": P}).spare("3", "5")',
    ),
    "spare poles": ('CB1 = Disconnect("CB1").spare("3..6")', "", 'CB1.pin("2", P)'),
}


def not_fed(built: BuiltProject) -> dict[str, tuple[str, str]]:
    """Return the message and the hint of each `not-fed` finding, by the text at its caret."""
    return {caret_text(f): (f.message, f.hint) for f in built.findings if f.code == "not-fed"}


@pytest.mark.parametrize("wire_first", [False, True], ids=["feed first", "wire first"])
@pytest.mark.parametrize(("devices", "rows", "feed"), BACKWARD.values(), ids=list(BACKWARD))
def test_a_switch_that_is_fed_at_its_load_side_says_so(
    tmp_path: Path, devices: str, rows: str, feed: str, wire_first: bool
) -> None:
    lines = "\n".join([feed, FROM_CB1][:: -1 if wire_first else 1])
    _, built = build_any(tmp_path, panel(f"{devices}\n{R1}\n{R2}\n{lines}", f"{LOAD_R1}\n{rows}"))
    assert not_fed(built) == {
        'CB1["1"]': (
            "the supply of CB1 is on pin 2, its load side",
            "move the supply to pin 1, and start the wire to the load at pin 2",
        )
    }


LINES = 'L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac"); PE = Rail.earth("PE")\n'
MOTOR = f'{LINES}M1 = Motor("M1").pin(Earth, PE)\n'
FED_AT_2 = 'CB3.pin({"2": L1, "4": L2, "6": L3})'
ALL_POLES = (
    "the supply of {} is on pins 2, 4 and 6, its load side",
    "move the supply to pins 1, 3 and 5, and start the wires to the load at pins 2, 4 and 6",
)


@pytest.mark.parametrize("wire_first", [False, True], ids=["feed first", "wire first"])
@pytest.mark.parametrize(
    ("wires", "places"),
    [
        ("", ['"1"', '"3"', '"5"']),
        (
            'M1.pin({"T1": CB3["1"], "T2": CB3["3"], "T3": CB3["5"]})',
            ['CB3["1"]', 'CB3["3"]', 'CB3["5"]'],
        ),
        (
            'M1.pin("T1", CB3["1"])\nM1.pin("T2", CB3["3"])\nM1.pin("T3", CB3["5"])',
            ['CB3["1"]', 'CB3["3"]', 'CB3["5"]'],
        ),
        (
            'M1.pin("T3", CB3["5"])\nM1.pin("T2", CB3["3"])\nM1.pin("T1", CB3["1"])',
            ['CB3["5"]', 'CB3["3"]', 'CB3["1"]'],
        ),
    ],
    ids=["a row", "one .pin()", "a .pin() for each pole", "the last pole first"],
)
def test_a_breaker_that_is_fed_at_its_load_side_is_one_finding(
    tmp_path: Path, wires: str, places: list[str], wire_first: bool
) -> None:
    lines = "\n".join([FED_AT_2, wires][:: -1 if wire_first else 1])
    rows = LOAD_R1 if wires else f'{LOAD_R1}\nwith power(CB3["1", "3", "5"]): load(M1)'
    devices = f'{MOTOR}CB3 = Breaker("CB3", poles=3)\n{R1}\n{lines}'
    _, built = build_any(tmp_path, panel(devices, rows))
    (finding,) = without_ratings(built.findings)
    assert (finding.message, finding.hint) == tuple(text.format("CB3") for text in ALL_POLES)
    # Each pole has a caret, in the order of the file.
    assert [caret_text(finding, n) for n in range(len(finding.frames))] == places


def test_a_pole_with_no_feed_keeps_its_finding_beside_the_turned_poles(tmp_path: Path) -> None:
    devices = f'{MOTOR}CB3 = Breaker("CB3", poles=3)\n{R1}\n' + FED_AT_2.replace(', "6": L3', "")
    rows = f'{LOAD_R1}\nwith power(CB3["1", "3", "5"]): load(M1)'
    _, built = build_any(tmp_path, panel(devices, rows))
    # One finding names both pins of the pole, and CB3:6 has none of its own.
    assert sorted((f.code, f.message) for f in without_ratings(built.findings)) == [
        (
            "not-fed",
            'nothing else connects CB3["5"], and CB3:6 on the other side of its pole is '
            "unconnected too",
        ),
        ("not-fed", "the supply of CB3 is on pins 2 and 4, its load side"),
    ]


@pytest.mark.parametrize(("start", "other"), [("1", "2"), ("2", "1")])
def test_a_pole_with_no_wire_on_either_side_is_one_finding(
    tmp_path: Path, start: str, other: str
) -> None:
    rows = f'{LOAD_R1}\nwith power(CB1["{start}"], ret=N1): load(R2)'
    _, built = build_any(tmp_path, panel(f"{CB1}\n{R1}\n{R2}", rows))
    assert [(f.code, f.message, f.hint) for f in without_ratings(built.findings)] == [
        (
            "not-fed",
            f'nothing else connects CB1["{start}"], and CB1:{other} on the other side of its '
            "pole is unconnected too",
            "connect both screws to their points with a row, a .pin() or ret=",
        )
    ]
    # A spare on the other side is no open pin.
    spare = CB1 + f'.spare("{other}")'
    _, built = build_any(tmp_path, panel(f"{spare}\n{R1}\n{R2}", rows))
    assert [f.message for f in without_ratings(built.findings)] == [
        f'nothing else connects CB1["{start}"]'
    ]


@pytest.mark.parametrize("wire_first", [False, True], ids=["feed first", "wire first"])
def test_a_load_side_with_only_the_neutral_names_the_neutral(
    tmp_path: Path, wire_first: bool
) -> None:
    lines = "\n".join(['CB1.pin("2", N1)', FROM_CB1][:: -1 if wire_first else 1])
    _, built = build_any(tmp_path, panel(f"{CB1}\n{R1}\n{R2}\n{lines}", LOAD_R1))
    assert not_fed(built) == {
        'CB1["1"]': (
            "only the neutral N1 comes to pin 2 of CB1, its load side, and nothing comes to pin 1",
            "feed pin 1 from a line, and put the wire to the load on pin 2",
        )
    }


def test_a_load_side_with_a_line_and_the_neutral_has_the_supply(tmp_path: Path) -> None:
    devices = f'CB1 = Breaker("CB1", poles=2).pin({{"2": P, "4": N1}})\n{R1}\n{R2}'
    rows = f'{LOAD_R1}\nwith power(CB1["1"], ret=CB1["3"]): load(R2)'
    said = not_fed(build_any(tmp_path, panel(devices, rows))[1])
    assert [message for message, _ in said.values()] == [
        "the supply of CB1 is on pins 2 and 4, its load side"
    ]


CB2 = CB1.replace("CB1", "CB2")
TURNED = (
    "the supply of {} is on pin 2, its load side",
    "move the supply to pin 1, and start the wire to the load at pin 2",
)
# Each case: the devices, the rows, the .pin()s from the supply to R2, and the devices whose
# supply is on the load side.
IN_A_CHAIN = {
    "two breakers": (
        f"{CB1}\n{CB2}",
        "",
        ['CB1.pin("2", P)', 'CB2.pin("2", CB1["1"])', 'R2.pin("A1", CB2["1"])'],
        ["CB1", "CB2"],
    ),
    "a terminal between them": (
        f"{CB1}\n{CB2}\n{TB}",
        'with power(CB1["1"]): feed(TB[1])',
        ['CB1.pin("2", P)', 'CB2.pin("2", TB[1])', 'R2.pin("A1", CB2["1"])'],
        ["CB1", "CB2"],
    ),
    "a row through the second one": (
        f"{CB1}\n{CB2}\n{R4}",
        'with power(CB1["1"]):\n    with wire(CB2): load(R4)',
        ['CB1.pin("2", P)', 'R2.pin("A1", P)', 'R4.pin("A2", N1)'],
        ["CB1"],
    ),
}


@pytest.mark.parametrize("wire_first", [False, True], ids=["feed first", "wire first"])
@pytest.mark.parametrize(
    ("devices", "rows", "pins", "turned"), IN_A_CHAIN.values(), ids=list(IN_A_CHAIN)
)
def test_each_switch_of_a_chain_that_is_fed_at_its_load_side_says_so(
    tmp_path: Path, devices: str, rows: str, pins: list[str], turned: list[str], wire_first: bool
) -> None:
    lines = "\n".join([*pins, 'R2.pin("A2", N1)'][:: -1 if wire_first else 1])
    _, built = build_any(tmp_path, panel(f"{devices}\n{R1}\n{R2}\n{lines}", f"{LOAD_R1}\n{rows}"))
    assert not_fed(built) == {f'{tag}["1"]': (TURNED[0].format(tag), TURNED[1]) for tag in turned}


# Each case: the devices, the rows, and the .pin()s that bring a supply to pin 2 of CB2 through
# another switch that is the right way round. CB2 is then turned, or its feed is missing.
THROUGH_A_SWITCH = {
    "a breaker": (f"{CB1}\n{CB2}", "with power(P): feed(CB1)", ['CB2.pin("2", CB1["2"])']),
    "a breaker and a terminal": (
        f"{CB1}\n{CB2}\n{TB}",
        "with power(P):\n    with wire(CB1): feed(TB[1])",
        ['CB2.pin("2", TB[1])'],
    ),
    "a contact in a row": (
        f'{CB2}\n{R3}\nR3.spare("coil")',
        "with power(P): feed(R3.contact)",
        ['CB2.pin("2", R3["14"])'],
    ),
}


@pytest.mark.parametrize("wire_first", [False, True], ids=["feed first", "wire first"])
@pytest.mark.parametrize(
    ("devices", "rows", "pins"), THROUGH_A_SWITCH.values(), ids=list(THROUGH_A_SWITCH)
)
def test_a_supply_from_the_load_side_of_another_switch_gives_both_ways_out(
    tmp_path: Path, devices: str, rows: str, pins: list[str], wire_first: bool
) -> None:
    lines = [*pins, 'R2.pin("A1", CB2["1"]).pin("A2", N1)'][:: -1 if wire_first else 1]
    text = panel("\n".join([devices, R1, R2, *lines]), f"{LOAD_R1}\n{rows}")
    assert not_fed(build_any(tmp_path, text)[1]) == {
        'CB2["1"]': (
            "a supply comes to pin 2 of CB2, its load side, and none to pin 1",
            "feed pin 1. Or, if CB2 is the wrong way round, move the supply to pin 1, and start "
            "the wire to the load at pin 2",
        )
    }


@pytest.mark.parametrize("wire_first", [False, True], ids=["feed first", "wire first"])
def test_a_supply_on_one_throw_of_a_selector_never_comes_out_at_the_other(
    tmp_path: Path, wire_first: bool
) -> None:
    # S1's common is 11. A supply on 14 can't come to 12, so CB1 has no supply on its load side.
    pins = ['S1.pin("14", P)', 'CB1.pin("2", S1["12"])', FROM_CB1]
    devices = [CB1, 'S1 = ControlRelay("S1", contacts="SPDT")', R1, R2]
    lines = [*devices, *pins[:: -1 if wire_first else 1]]
    said = not_fed(build_any(tmp_path, panel("\n".join(lines), LOAD_R1))[1])
    assert said['CB1["1"]'][0] == 'nothing else connects CB1["1"]'


def test_a_core_of_a_cable_feeds_a_load_side(tmp_path: Path) -> None:
    after = (
        'W1 = Cable("W1", cores=["BK"], ends=(MAIN, Location("Field")))\n'
        f'CB1.pin("2", W1.BK)\n{FROM_CB1}\n'
        'with Sheet("T"):\n    with power(P): feed(W1.BK)\n'
    )
    _, built = build_any(tmp_path, panel(f"{CB1}\n{R1}\n{R2}", LOAD_R1, after))
    assert not_fed(built)['CB1["1"]'][0] == "the supply of CB1 is on pin 2, its load side"


@pytest.mark.parametrize("wire_first", [False, True], ids=["pin first", "wire first"])
@pytest.mark.parametrize(
    ("devices", "pinned"),
    [
        (f"{CB1}\n{R3}", 'CB1.pin("2", R3["A1"])\nR3.pin("A2", N1)'),
        (f"{CB1}\n{TB}", 'CB1.pin("2", TB[1])'),
        (f"{CB1}\n{BANK}", 'CB1.pin("2", TB.P)'),
        (f"{CB1}\n{R3}\n{R4}", 'R3.pin("13", R4["13"])\nCB1.pin("2", R3["13"])'),
        (f'{CB1}\nPE = Rail.earth("PE")', 'CB1.pin("2", PE)'),
        ('CB1 = ControlRelay("CB1", contacts="SPDT")', 'CB1.pin("12", P).pin("14", P2)'),
    ],
    ids=[
        *("a coil", "a terminal with no feed", "a bank with no feed", "a dead chain"),
        *("an earth rail", "a changeover contact"),
    ],
)
def test_a_switch_with_no_feed_at_its_load_side_does_not_say_so(
    tmp_path: Path, devices: str, pinned: str, wire_first: bool
) -> None:
    start = "11" if "SPDT" in devices else "1"
    lines = [pinned, FROM_CB1.replace('CB1["1"]', f'CB1["{start}"]')][:: -1 if wire_first else 1]
    text = panel("\n".join([devices, R1, R2, *lines]), LOAD_R1)
    said = not_fed(build_any(tmp_path, text)[1])
    assert said[f'CB1["{start}"]'][0] == f'nothing else connects CB1["{start}"]'
    assert not [message for message, _ in said.values() if "load side" in message]


UNKNOWN = {
    'R1["Z9"]': ("ControlRelay has no pin 'Z9'", "A1, A2, 13, 14"),
    'R1["coil"]': ("ControlRelay has no pin 'coil'", "A1, A2, 13, 14"),
    'R1["1..2"]': ("ControlRelay has no pin '1..2'", "A1, A2, 13, 14"),
    "R1[True]": ("brackets accept only the label of a pin", "A1, A2, 13, 14"),
    "R1[[1]]": ("brackets accept only the label of a pin", "A1, A2, 13, 14"),
    "R1[1:2]": ("brackets accept only the label of a pin", "A1, A2, 13, 14"),
}


@pytest.mark.parametrize("item", UNKNOWN)
def test_an_unknown_label_lists_the_pins(tmp_path: Path, item: str) -> None:
    path = tmp_path / "panel.py"
    path.write_text(panel(f"{R1}\n{R2}", f"with power({item}, ret=N1): load(R2)"), encoding="utf-8")
    finding = refused(ferrule.record(path))
    problem, pins = UNKNOWN[item]
    assert finding.code == "unknown-pin"
    assert finding.where.line == 9
    assert finding.message == problem
    assert finding.hint == f"name one of its pins by its label: {pins}"


def test_an_int_label_is_the_same_screw(tmp_path: Path) -> None:
    text = GOOD["the input side of a contact"].replace('LS1["13"]', "LS1[13]")
    _, built = build_text(tmp_path, text, "panel.py")
    assert ("LS1:13", "LS2:13", "P") in wires(built)


def test_a_device_is_not_a_list(tmp_path: Path) -> None:
    text = panel(R1, "for x in R1: pass")
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(TypeError, match="not iterable"):
        ferrule.record(path)
