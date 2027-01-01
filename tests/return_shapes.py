"""Drawings with parts on the return side of a load, for the tests of `ferrule.grid`.

An odd return runs the Return pin of a load through contacts to a point, as in
`R1.pin(Return, And(LS2.no, N1))`. The sheet draws the contacts right of
the load, on the line of the pin.

`RETURNS` holds named drawings, one for each way that such a line can end and for each
mistake that a drawing can make with it. `return_sides()` is a Hypothesis strategy that
composes more of them. Many drawings of both have error findings. The grid must still
compose them, and every check of the grid must hold.
"""

from __future__ import annotations

from hypothesis import strategies as st

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load


class Latch(Device):
    coil = Load("A1", "B1", Return("A2"), symbol="coil", default=True)


P, Q, N1, N2 = Rail.supply("P", "Q", "N1", "N2")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
"""

DECLARATIONS = {
    "LS": 'LimitSwitch("{tag}")',
    "TS": 'TempSwitch("{tag}")',
    "R": 'ControlRelay("{tag}").spare("contact")',
    "CB": 'Breaker("{tag}", poles=3)',
    "LR": 'Latch("{tag}")',
    "MTR": 'Motor("{tag}").pin(Earth, PE)',
    "PX": 'Sensor("{tag}")',
}
STRIP = 'TB = Strip("TB", T=Terminals(40, wires=4), N=Bank(8))'
# The pins of PLC1, a C0-10DD2E-D that a pre-made cable joins to the terminal module ZL1, and the
# pin on the other side of each output.
CARD = "C1 X1 X2 X3 X4 C2 X5 X6 X7 X8 V1 Y1 Y2 Y3 Y4 V2 Y5 Y6 C0 24vdc 0V ETH".split()
FEEDS = {f"Y{n}": "V1" if n < 5 else "V2" for n in range(1, 7)}


def _card(rows: str) -> str:
    """Return the lines that declare PLC1 and ZL1, with each pin that *rows* leave out as a spare."""
    used = {pin for pin in FEEDS if f"PLC1.y[{pin[1]}]" in rows}
    used |= {FEEDS[pin] for pin in used} | {"C0"}
    if "PLC1.x[1]" in rows:
        used |= {"X1", "C1"}
    commons = "".join(
        f'.pin("{pin}", {to})' for pin, to in (("C0", "P"), ("C1", "N1")) if pin in used
    )
    spares = ", ".join(f'"{pin}"' for pin in CARD if pin not in used)
    return (
        f'    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE){commons}\n'
        f"    PLC1.spare({spares})\n"
        '    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])\n'
    )


def drawing(rows: str, module: bool = False) -> str:
    """Return a drawing file whose sheet holds *rows*, with the devices that the rows name.

    With *module*, the file declares PLC1 and its terminal module too.
    """
    tags = []
    for kind in DECLARATIONS:
        for n in range(1, 40):
            if f"{kind}{n}" in _words(rows):
                tags.append((kind, f"{kind}{n}"))
    text = HEAD + 'with Location("Main"):\n'
    text += "".join(f"    {tag} = {DECLARATIONS[kind].format(tag=tag)}\n" for kind, tag in tags)
    if "TB" in _words(rows):
        text += f"    {STRIP}\n"
    if module:
        text = "from ferrule.hardware.automationdirect import *\n" + text + _card(rows)
    return text + 'with Sheet("S"):\n' + rows


def _words(text: str) -> set[str]:
    """Return each run of letters and digits in *text*."""
    found = "".join(c if c.isalnum() else " " for c in text)
    return set(found.split())


_BLOCK = "    with power(P, ret=N1):\n"
_BANK = "    with power(N1): feed(TB.N)\n    with power(P, ret=TB.N):\n"
_OUTPUT = "    R1.pin(Return, And(PLC1.y[2], N1))\n"

# Drawings with a return through an output of a PLC that is wired through a terminal module.
THROUGH_A_MODULE = {
    "the drawing of issue 641": (
        "    with power(P):\n        with wire(LS1.no): load(R1)\n" + _OUTPUT
    ),
    "to the right rail, beside a load with no contact": _BLOCK
    + "        load(R2)\n        load(R1)\n"
    + _OUTPUT,
    "after another contact": _BLOCK
    + "        load(R1)\n    R1.pin(Return, And(LS1.no, PLC1.y[2], N1))\n",
    "before another contact": _BLOCK
    + "        load(R1)\n    R1.pin(Return, And(PLC1.y[2], LS1.no, N1))\n",
    "between two terminals": _BLOCK
    + "        load(R1)\n    R1.pin(Return, And(TB[1], PLC1.y[2], TB[2], N1))\n",
    "two outputs in series": _BLOCK
    + "        load(R1)\n    R1.pin(Return, And(PLC1.y[2], PLC1.y[5], N1))\n",
    "two loads, each through an output": _BLOCK
    + "        load(R1)\n        load(R2)\n"
    + _OUTPUT
    + "    R2.pin(Return, And(PLC1.y[5], N1))\n",
    "two loads, one with another contact first": _BLOCK
    + "        load(R1)\n        load(R2)\n"
    + _OUTPUT
    + "    R2.pin(Return, And(LS1.no, PLC1.y[5], N1))\n",
    "a second load on the Return pin of the first": (
        "    with power(P):\n        load(R1)\n        load(R2)\n"
        + _OUTPUT
        + "    R2.pin(Return, R1['A2'])\n"
    ),
    "a second load on the pin that the return enters": (
        "    with power(P):\n        load(R1)\n        load(R2)\n"
        + _OUTPUT
        + "    R2.pin(Return, PLC1['V1'])\n"
    ),
    "a load with one Return pin on two lines": (
        "    with power(P, Q):\n        load(LR1)\n    LR1.pin(Return, And(PLC1.y[2], N1))\n"
    ),
    "to the bank of ret=": _BANK
    + "        load(R2)\n        load(R1)\n    R1.pin(Return, And(PLC1.y[2], TB.N))\n",
    "to a terminal": (
        "    with power(N1): feed(TB[3])\n    with power(P):\n        load(R1)\n"
        "    R1.pin(Return, And(PLC1.y[2], TB[3]))\n"
    ),
    "under a row to an input and a row through an output": _BLOCK
    + "        with wire(LS1.no): sense(PLC1.x[1])\n        with wire(PLC1.y[5]): load(R2)\n"
    + "        load(R1)\n"
    + _OUTPUT,
}

RETURNS = {
    name: drawing(rows)
    for name, rows in {
        "one contact to the right rail": _BLOCK
        + "        load(R1)\n    R1.pin(Return, And(LS1.no, N1))\n",
        "a normally closed contact and a second contact": _BLOCK
        + "        with wire(LS1.no): load(R1)\n    R1.pin(Return, And(TS1.nc, LS2.no, N1))\n",
        "a contact to a rail under no ret=": (
            "    with power(P):\n        load(R1)\n    R1.pin(Return, And(LS1.no, N1))\n"
        ),
        "a contact to another rail than ret=": _BLOCK
        + "        load(R1)\n    R1.pin(Return, And(LS1.no, N2))\n",
        "a contact and a terminal": _BLOCK
        + "        load(R1)\n    R1.pin(Return, And(LS1.no, TB[1], N1))\n",
        "a contact to a terminal": _BLOCK
        + "        load(R1)\n    R1.pin(Return, And(LS1.no, TB[3]))\n",
        "a contact to the pin of another load": _BLOCK
        + "        load(R1)\n        load(R2)\n    R1.pin(Return, And(LS1.no, R2['A2']))\n",
        "a contact to a named point": _BLOCK
        + "        with wire(LS1.no) as X1: load(R2)\n        load(R1)\n"
        + "    R1.pin(Return, And(LS2.no, X1))\n",
        "two loads through contacts to a bank under no ret=": (
            "    with power(P):\n        load(R1)\n        load(R2)\n"
            "    R1.pin(Return, And(LS1.no, TB.N))\n    R2.pin(Return, And(LS2.no, TB.N))\n"
        ),
        # Each of the three returns passes a terminal of its own.
        "two loads through contacts to the bank of ret=": _BANK
        + "        load(R1)\n        load(R2)\n        load(R3)\n"
        + "    R1.pin(Return, And(LS1.no, TB.N))\n    R3.pin(Return, And(LS2.no, LS3.no, TB.N))\n",
        "a load in an Or row and a load in a row of that row": _BLOCK
        + "        with wire(Or(LS1.no, LS2.no)):\n            load(R1)\n"
        + "            with wire(LS3.no): load(R2)\n"
        + "    R1.pin(Return, And(LS4.no, N1))\n    R2.pin(Return, And(LS5.no, LS6.no, N1))\n",
        "a load in a nested block with a ret= of its own": _BLOCK
        + "        load(R1)\n        with power(P, ret=N2):\n            load(R2)\n"
        + "    R1.pin(Return, And(LS1.no, N1))\n    R2.pin(Return, And(LS2.no, N2))\n",
        "a block that starts at a pin of a contact": _BLOCK
        + "        load(R1)\n    R1.pin(Return, And(LS1.no, LS2.no, N1))\n"
        + "    with power(LS1['14'], ret=N1): load(R2)\n",
        "a load of three lines above a load with a contact": (
            "    with power(L1, L2, L3):\n        with wire(CB1): load(MTR1)\n" + _BLOCK
        )
        + "        load(R1)\n    R1.pin(Return, And(LS1.no, N1))\n",
        # One Return pin ends both lines of the latch. The page draws its contacts once.
        "a load with one Return pin on two lines": (
            "    with power(P, Q):\n        load(LR1)\n    LR1.pin(Return, And(LS1.no, LS2.no, N1))\n"
        ),
        # The drawings below have error findings.
        "a contact that a header names too": _BLOCK
        + "        with wire(LS1.no): load(R2)\n        load(R1)\n    R1.pin(Return, And(LS1.no, N1))\n",
        "a breaker of three poles as a contact": _BLOCK
        + "        load(R1)\n    R1.pin(Return, And(CB1, N1))\n",
        "a contact with no normally closed side": _BLOCK
        + "        load(R1)\n    R1.pin(Return, And(LS1.nc, LS2.no, N1))\n",
        "a Return pin that a second load lands on a pin of the contact": _BLOCK
        + "        load(R1)\n        load(R2)\n"
        + "    R1.pin(Return, And(LS1.no, N1))\n    R2.pin(Return, LS1['13'])\n",
        # The review of this module found the next two. The header cell of LS1 has a name of
        # the point after it, and the check must still ask the cell right of R1 to land.
        "a contact that a header with a name and no body names too": (
            "    with power(P):\n        with wire(LS1.no) as X1: ...\n"
            "    with power(P, ret=N1):\n        load(R1)\n"
            "    R1.pin(Return, And(LS1.no, N1))\n"
            "    with power(X1): load(R2)\n    R2.pin(Return, N2)\n"
        ),
        "a last contact of two returns that a header names too": _BLOCK
        + "        with wire(LS1.no) as X1: load(R3)\n        load(R1)\n        load(R2)\n"
        + "    R1.pin(Return, And(LS1.no, N1))\n    R2.pin(Return, And(LS2.no, LS1.no, N1))\n",
        # Hypothesis found this one. LS3 ends the odd return of R2, and the odd return of
        # R1 runs through it to LS4.
        "a last contact that another return runs through": _BLOCK
        + "        with wire(Or(LS3.no, LS5.no)): load(R1)\n        load(R2)\n"
        + "    R1.pin(Return, And(LS3.no, LS4.no, N2))\n    R2.pin(Return, And(LS2.no, LS3.no, TB.N))\n",
        # Hypothesis found the next two. LS1 is in the returns of two loads, and each return goes on
        # to N1 by a terminal of its own. The page had a line of no wire. The rows name no side of
        # the contacts, as the drawings that Hypothesis found did.
        "one contact in two returns to a terminal each, issue 235": _BLOCK
        + "        load(R1)\n        load(R2)\n        load(R3)\n"
        + "    R1.pin(Return, And(LS1, TB[1], N1))\n    R3.pin(Return, And(LS1, TB[2], TB.N))\n",
        "one contact in a row and in two returns, issue 235": _BLOCK
        + "        with wire(LS1): load(R1)\n        load(R2)\n        load(R3)\n"
        + "    R2.pin(Return, And(LS1, TB[1], TB.N))\n"
        + "    R3.pin(Return, And(LS2, LS1, TB[2], N1))\n",
        # Hypothesis found this one. The odd return of R3, which no row draws, puts both
        # sides of R2 on the point of the bank. The line into R2 starts at LS3.
        "a load with the point of the bank on both sides": (
            "    with power(P, ret=TB.N):\n        with power(P):\n"
            "            with wire(Or(LS1.no, LS2.no)): load(R1)\n"
            "        with wire(LS3.no): load(R2)\n"
            "    R3.pin(Return, And(LS3.no, TB[2], TB.N))\n"
        ),
        # Hypothesis found the next five. Each has an odd return that ends at N1, and the bank of
        # ret= is on the point of N1. The line from the last contact ran into the bank's rail,
        # whose name gives a terminal of the bank, so the page drew a wire from that terminal
        # to the contact. The rail of a bank that only taps reach gave a terminal too.
        "odd returns to the rail that feeds the bank of ret=": (
            "    with power(N1): feed(TB.N)\n"
            "    with power(P, ret=TB.N):\n"
            "        load(R1)\n        load(R2)\n        load(R3)\n        load(R4)\n"
            "    with power(P, ret=TB.N):\n        load(R5)\n        load(R6)\n"
            "    R3.pin(Return, And(LS1.no, N1))\n    R4.pin(Return, And(LS2.no, N1))\n"
            "    R6.pin(Return, And(LS3.no, N1))\n"
        ),
        "a bank's rail that only taps of an earlier block reach, issue 271": (
            "    with power(P, ret=N1):\n"
            "        load(R1)\n        load(R2)\n        load(R3)\n        load(R4)\n"
            "        load(R5)\n"
            "    with power(N1): feed(TB.N)\n"
            "    with power(P, ret=TB.N):\n"
            "        load(R6)\n"
            "        with wire(LS8.no) as X1: load(R7)\n"
            "        with wire(LS12.no) as X2: load(R8)\n"
            "        load(R9)\n"
            "    with power(P, ret=TB.N):\n"
            "        with wire(LS13.no): load(R10)\n"
            "        with power(P):\n"
            "            with wire(LS15.no) as X3: load(R11)\n"
            "            with wire(LS16.no) as X4: load(R12)\n"
            "    R1.pin(Return, And(LS1.no, LS2.no, N1))\n"
            "    R3.pin(Return, And(LS3.no, LS4.no, LS5.no, TB.N))\n"
            "    R4.pin(Return, And(LS6.no, N1))\n"
            "    R5.pin(Return, And(LS7.no, N1))\n"
            "    R7.pin(Return, And(LS9.no, LS10.no, LS11.no, N1))\n"
            "    R9.pin(Return, And(TS1.nc, TS2.nc, TS3.nc, R8['A2']))\n"
            "    R10.pin(Return, And(LS14.no, TS4.nc, TS5.nc, TB.N))\n"
            "    R12.pin(Return, And(LS16.no, TB[1], N1))\n"
        ),
        "an odd return to the rail of the bank of ret= among many blocks, issue 283": (
            "    with power(N1): feed(TB.N)\n"
            "    with power(P, ret=TB.N):\n        load(R1)\n        load(R2)\n"
            "    with power(P, ret=N1):\n"
            "        with wire(LS4.no) as X1: load(R3)\n"
            "        with wire(LS6.no) as X2: load(R4)\n"
            "        with power(P):\n"
            "            with wire(LS8.no) as X3: load(R5)\n"
            "        with wire(Or(LS9.no, LS10.no)): load(R6)\n"
            "        with power(P):\n"
            "            with wire(LS12.no): load(R7)\n"
            "            with wire(Or(LS13.no, LS14.no)): load(R8)\n"
            "        load(R9)\n"
            "    with power(P, ret=TB.N):\n"
            "        with wire(LS16.no): load(R10)\n"
            "        with wire(LS17.no): load(R11)\n"
            "        with wire(LS19.no) as X4: load(R12)\n"
            "        with wire(LS20.no) as X5: load(R13)\n"
            "    R2.pin(Return, And(LS1.no, LS2.no, LS3.no, N1))\n"
            "    R3.pin(Return, And(LS5.no, N1))\n"
            "    R4.pin(Return, And(LS7.no, N1))\n"
            "    R5.pin(Return, And(LS8.no, LS4.no, TB[1], N1))\n"
            "    R6.pin(Return, And(LS11.no, TB[2], TS1.nc, TB.N))\n"
            "    R8.pin(Return, And(LS9.no, LS10.no, TB[3], N1))\n"
            "    R9.pin(Return, And(TS2.nc, LS15.no, TS3.nc, TB.N))\n"
            "    R10.pin(Return, And(TS4.nc, LS6.no, N2))\n"
            "    R11.pin(Return, And(LS18.no, N1))\n"
            "    R13.pin(Return, And(LS21.no, LS22.no, LS23.no, R5['A2']))\n"
        ),
        "a terminal of an odd return to the rail of the bank of an outer ret=, issue 283": (
            "    with power(N1): feed(TB.N)\n"
            "    with power(P, ret=TB.N):\n"
            "        load(R1)\n        load(R2)\n        load(R3)\n"
            "        with power(P):\n"
            "            with wire(LS2.no): load(R4)\n"
            "        with wire(LS6.no) as X1: load(R5)\n"
            "    with power(P, ret=TB.N):\n"
            "        with power(P):\n"
            "            with wire(LS8.no) as X2: load(R6)\n"
            "        with power(P, ret=N1):\n"
            "            load(R7)\n"
            "        with power(P):\n"
            "            with wire(LS11.no) as X3: load(R8)\n"
            "            with wire(LS13.no): load(R9)\n"
            "    with power(P, ret=N1):\n"
            "        with power(P, ret=N2):\n"
            "            with wire(LS14.no) as X4: load(R10)\n"
            "        with wire(LS15.no) as X5: load(R11)\n"
            "        with wire(LS16.no): load(R12)\n"
            "        with wire(LS17.no): load(R13)\n"
            "    R3.pin(Return, And(LS1.no, N1))\n"
            "    R4.pin(Return, And(LS3.no, LS4.no, LS5.no, N1))\n"
            "    R5.pin(Return, And(LS7.no, LS2.no, N1))\n"
            "    R7.pin(Return, And(LS9.no, TS1.nc, LS10.no, X1))\n"
            "    R8.pin(Return, And(LS11.no, LS12.no, N2))\n"
            "    R9.pin(Return, And(TB[1], N1))\n"
            "    R11.pin(Return, And(TB[2], TB[3], N2))\n"
        ),
        "two terminals of an odd return to the rail of the bank of ret=, issue 283": (
            "    with power(N1): feed(TB.N)\n"
            "    with power(P, ret=TB.N):\n"
            "        load(R1)\n        load(R2)\n"
            "        with power(P):\n            load(R3)\n"
            "        with power(P):\n"
            "            with wire(Or(LS1.no, LS2.no)): load(R4)\n"
            "            load(R5)\n"
            "        load(R6)\n"
            "        with wire(Or(LS5.no, LS6.no)): load(R7)\n"
            "    with power(P, ret=N1):\n"
            "        with power(P, ret=N2):\n            load(R8)\n            load(R9)\n"
            "        load(R10)\n"
            "    with power(P, ret=TB.N):\n"
            "        with wire(LS10.no) as X1: load(R11)\n"
            "        load(R12)\n"
            "        with wire(LS11.no): load(R13)\n"
            "        load(R14)\n"
            "    R4.pin(Return, And(LS3.no, N1))\n"
            "    R5.pin(Return, And(TB[1], TB[2], LS2.no, R2['A2']))\n"
            "    R6.pin(Return, And(LS4.no, TB.N))\n"
            "    R8.pin(Return, And(TS1.nc, LS5.no, TS2.nc, N2))\n"
            "    R9.pin(Return, And(LS1.no, LS7.no, LS8.no, N2))\n"
            "    R10.pin(Return, And(LS9.no, N2))\n"
            "    R11.pin(Return, And(LS6.no, R8['A2']))\n"
            "    R13.pin(Return, And(LS12.no, TB[3], TB[4], N1))\n"
            "    R14.pin(Return, And(TB[6], TB[5]))\n"
        ),
        # A review found this one. The 0 V lead of PX1 is a stub of the third block, with a wire
        # to the bank. Its wire kept the rail of the second block named "TB-41 / N1", though no
        # line of that block reaches the rail.
        "a sensor's stub in another block on the bank of ret=": (
            "    with power(N1): feed(TB.N)\n"
            "    with power(P, ret=TB.N):\n"
            "        load(R1)\n        load(R2)\n        load(R3)\n        load(R4)\n"
            "    with power(P, ret=TB.N):\n        load(R5)\n        load(R6)\n"
            "    with power(P, ret=TB.N):\n"
            "        with wire(PX1): load(R7)\n"
            "    R3.pin(Return, And(LS1.no, N1))\n    R4.pin(Return, And(LS2.no, N1))\n"
            "    R6.pin(Return, And(LS3.no, N1))\n"
        ),
        # A review found the next six. The outer block returns only by an odd return to N1. A
        # stub of the nested block, whose `ret=` the build picked or named the stub's wire for,
        # kept the outer rail named with a terminal of the bank, or with the bank.
        "a stub of a nested ret= on the bank of an outer ret=": (
            "    with power(N1): feed(TB.N)\n"
            "    with power(P, ret=TB.N):\n        load(R2)\n"
            "        with power(P, ret=TB.N):\n            with wire(PX1): load(R1)\n"
            "    R2.pin(Return, And(LS1.no, N1))\n"
        ),
        "a stub and another load of a nested ret= on the bank of an outer ret=": (
            "    with power(N1): feed(TB.N)\n"
            "    with power(P, ret=TB.N):\n        load(R2)\n"
            "        with power(P, ret=TB.N):\n"
            "            with wire(PX1): load(R1)\n            load(R3)\n"
            "    R2.pin(Return, And(LS1.no, N1))\n    R1.pin(Return, And(LS2.no, N1))\n"
        ),
        "a stub of a nested ret= on a terminal, under a ret= on the bank": (
            "    with power(N1): feed(TB.N)\n"
            "    with power(P, ret=TB.N):\n        load(R2)\n"
            "        with power(P, ret=TB[43]):\n            with wire(PX1): load(R1)\n"
            "    R2.pin(Return, And(LS1.no, N1))\n    R1.pin(Return, And(LS2.no, N1))\n"
        ),
        "a stub and an odd return of a nested ret= on the bank of an outer ret=": (
            "    with power(N1): feed(TB.N)\n"
            "    with power(P, ret=TB.N):\n        load(R2)\n"
            "        with power(P, ret=TB.N):\n            with wire(PX1): load(R1)\n"
            "    R2.pin(Return, And(LS1.no, N1))\n    R1.pin(Return, And(LS2.no, N1))\n"
        ),
        "a stub of a nested ret= on a rail, under ret= on a terminal and on the bank": (
            "    with power(N1): feed(TB.N)\n"
            "    with power(P, ret=TB.N):\n        load(R2)\n"
            "        with power(P, ret=TB[43]):\n            load(R3)\n"
            "            with power(P, ret=N1):\n                with wire(PX1): load(R1)\n"
            "    R2.pin(Return, And(LS1.no, N1))\n    R3.pin(Return, And(LS2.no, N1))\n"
        ),
        "a stub of a nested ret= on the bank, under a ret= on a terminal": (
            "    with power(N1): feed(TB.N)\n"
            "    with power(P, ret=TB[44]):\n        load(R2)\n"
            "        with power(P, ret=TB.N):\n            with wire(PX1): load(R1)\n"
            "    R2.pin(Return, And(LS1.no, N1))\n    R1.pin(Return, And(LS2.no, N1))\n"
        ),
        # A review found this one. The build picked the terminal of `ret=TB[43]` for the wire
        # of PX1's stub in the third block. That wire kept the rail of the second block named
        # "TB-43 / N1", though no line of that block reaches the rail.
        "a stub of another block on the terminal of ret=, after loads on the bank": (
            "    with power(N1): feed(TB.N)\n"
            "    with power(P, ret=TB.N):\n        load(R2)\n        load(R3)\n        load(R4)\n"
            "    with power(P, ret=TB[43]):\n        load(R1)\n"
            "    with power(P, ret=TB.N):\n        with wire(PX1): load(R8)\n"
            "    R1.pin(Return, And(LS1.no, N1))\n    R8.pin(Return, And(LS2.no, N1))\n"
        ),
        # Enough loads for three pages of the style. A cut between two tracks leaves each
        # contact beside its load.
        "thirty loads, every second one through a contact": _BLOCK
        + "".join(f"        load(R{n})\n" for n in range(1, 31))
        + "".join(f"    R{n}.pin(Return, And(LS{n}.no, N1))\n" for n in range(1, 31, 2)),
    }.items()
} | {
    f"through a module: {name}": drawing(rows, module=True)
    for name, rows in THROUGH_A_MODULE.items()
}


@st.composite
def return_sides(draw: st.DrawFn, module: bool = False) -> str:
    """Return a drawing of one to three blocks whose loads return through contacts.

    A block starts from P. It has no `ret=`, a rail or a bank. A child is a
    load, a row, an `Or` row or a nested block. About two loads in three
    have an odd return of one to three contacts. A contact is a limit
    switch, a normally closed temperature switch or a terminal. One in
    eight is a switch that a header of the sheet names, which is an error.
    With *module*, at most two contacts of the drawing are outputs of a PLC
    on a terminal module. The free pins of the module take about 18 tracks,
    so such a drawing takes longer to check.
    The line ends at the rail of the block, another rail, the bank, a
    terminal, the Return pin of an earlier load or a named point.
    """
    count = {"R": 0, "LS": 0, "TS": 0, "TB": 0, "X": 0}
    pins: list[str] = []
    loads: list[str] = []
    headed: list[str] = []
    names: list[str] = []
    outputs = [5, 2] if module else []

    def new(kind: str) -> str:
        count[kind] += 1
        return f"{kind}{count[kind]}"

    def contact() -> str:
        if outputs and draw(st.booleans()):
            return f"PLC1.y[{outputs.pop()}]"
        kind = draw(st.sampled_from(("LS", "LS", "TS", "TB", "again")))
        if kind == "again" and headed:
            return draw(st.sampled_from(headed))
        if kind == "TB":
            return f"TB[{new('TB')[2:]}]"
        if kind == "TS":
            return f"{new('TS')}.nc"
        return f"{new('LS')}.no"

    def load(ret: str) -> str:
        tag = new("R")
        if draw(st.integers(0, 2)):
            ends = ["N1", "N2", "TB.N", f"TB[{count['TB'] + 1}]"]
            ends += [ret.partition("=")[2]] * 3 if ret else []
            ends += [f"{draw(st.sampled_from(loads))}['A2']"] if loads else []
            ends += [draw(st.sampled_from(names))] if names else []
            end = draw(st.sampled_from(ends))
            if end.startswith("TB["):
                new("TB")
            contacts = [contact() for _ in range(draw(st.integers(1, 3)))]
            pins.append(f"    {tag}.pin(Return, And({', '.join(contacts)}, {end}))\n")
        loads.append(tag)
        return f"load({tag})"

    def switch() -> str:
        headed.append(f"{new('LS')}.no")
        return headed[-1]

    def child(depth: int, ret: str) -> list[str]:
        kinds = ["load", "load", "row", "named", "or"] + (["power"] if depth else [])
        match draw(st.sampled_from(kinds)):
            case "load":
                return [load(ret)]
            case "row":
                return [f"with wire({switch()}): {load(ret)}"]
            case "named":
                names.append(new("X"))
                return [f"with wire({switch()}) as {names[-1]}: {load(ret)}"]
            case "or":
                return [f"with wire(Or({switch()}, {switch()})): {load(ret)}"]
            case _:
                inner = draw(st.sampled_from(("", ", ret=N1", ", ret=N2")))
                body = [
                    line
                    for _ in range(draw(st.integers(1, 2)))
                    for line in child(depth - 1, inner or ret)
                ]
                return [f"with power(P{inner}):", *(f"    {line}" for line in body)]

    rows = ""
    for _ in range(draw(st.integers(1, 3))):
        ret = draw(st.sampled_from(("", ", ret=N1", ", ret=N1", ", ret=TB.N")))
        if ret == ", ret=TB.N" and "feed(TB.N)" not in rows:
            rows += "    with power(N1): feed(TB.N)\n"
        body = [line for _ in range(draw(st.integers(1, 6))) for line in child(1, ret)]
        rows += f"    with power(P{ret}):\n" + "".join(f"        {line}\n" for line in body)
    return drawing(rows + "".join(pins), module=module and len(outputs) < 2)
