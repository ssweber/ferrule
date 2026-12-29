"""Drawings that Hypothesis composed, for `tests/test_grid.py`.

An earlier layout joined two poles of a breaker in each drawing of `SHORTS`, and set a block
of each aside so that it drew no short. Hypothesis found each drawing of
`FOUND` when its grid did not check clean, or when the check did not miss a glyph that the test
took away. The grid of every drawing here must check clean.

`ORDERS` holds drawings in which a block starts at a pin that a row of the same sheet draws.
Each entry is the drawing with the block above the row, and then with the block below it.
The grid must draw the same in both.

In each drawing of `RINGS`, a block starts at a terminal that stands right of the block's own
line, in its row or in a row that the block feeds through another block. The build reports
errors in each. The grid must still compose and check clean.

Each drawing of `OVERLAPS` draws one level step with two lines. Each step is one link, which
carries each wire once, so each checks clean.

`LEFTOVERS` holds drawings of a card on a ZIPLink cable, whose rows are on one, two or three sheets.
Each has the pins that no row uses, by the sheet that draws them. `SPARED` holds drawings of a
cable with spare cores, and `tests/test_leftovers.py` reads both.
"""

from __future__ import annotations

from collections.abc import Sequence

SHORTS = {
    "a short on two poles of a breaker, Hypothesis run n3_1_3": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    CB2 = Breaker("CB2", poles=3)
    MTR3 = Motor("MTR3").pin(Earth, PE)
    CB3 = Breaker("CB3", poles=3)
    MTR4 = Motor("MTR4").pin(Earth, PE)
    MTR5 = Motor("MTR5", "BlowerMotorDrive").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(6, wires=4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(CB3) as T2: ...
    with power(T1):
        load(MTR1)
    with power(T1):
        load(MTR2)
        with wire(CB2):
            load(MTR3)
            with wire(Or(And(T2, TB[1, 2, 3]), TB[4, 5, 6])):
                load(MTR4)
                load(MTR5)
""",
    "a short on two poles of a breaker, Hypothesis run n3_2_1": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
EARTH2 = Rail.earth("EARTH2")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    CB3 = Breaker("CB3", poles=3)
    CB4 = Breaker("CB4", poles=3)
    CB5 = Breaker("CB5", poles=3)
    CB6 = Breaker("CB6", poles=3)
    CB7 = Breaker("CB7", poles=3)
    CB8 = Breaker("CB8", poles=3)
    CB9 = Breaker("CB9", poles=3)
    CB10 = Breaker("CB10", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    CB11 = Breaker("CB11", poles=3)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
    MTR4 = Motor("MTR4").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(3, wires=4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(CB2) as T2: ...
    with power(L1, L2, L3):
        with wire(CB6) as T3: ...
    with power(L1, L2, L3):
        with wire(CB9) as T4: ...
    with power(L1, L2, L3):
        with wire(CB11) as T5: ...
    with power(L1, L2, L3):
        with wire(Or(Or(T1, And(T2, CB3)), And(Or(CB4, CB5, T3), CB7)), Or(CB8, T4)):
            with wire(T1, TB[1, 2, 3]):
                with wire(CB10) as Z1: ...
                with wire(T5):
                    load(MTR2)
                    load(MTR3)
    with power(L1, L2, L3):
        load(MTR4)
    with power(Z1): load(MTR1)
""",
}

FOUND = {
    # Issue 198. The build rejects each of the next three, because a name is alone in a header, and
    # it empties that header. No link listed the wire that runs back to P through the row's name.
    "an Or from a name alone in a header": """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    LS3, LS6 = LimitSwitch("LS3"), LimitSwitch("LS6")
    R3 = ControlRelay("R3").spare("contact")
    R4 = ControlRelay("R4").spare("contact")
    TB = Strip("TB", T=Terminals(4, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS3.no) as X2: load(R3)
    with power(P, ret=N1):
        with wire(X2) as Z1:
            with wire(TB[2], Or(Z1, LS6.no)): load(R4)
""",
    "an Or from a name alone in a header, after two terminals": """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    LS18, LS19, LS20 = LimitSwitch("LS18"), LimitSwitch("LS19"), LimitSwitch("LS20")
    R13, R14 = ControlRelay("R13"), ControlRelay("R14")
    TB = Strip("TB", T=Terminals(6, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS18.no) as X5: load(R13)
    with power(P, ret=N1):
        with wire(X5) as Z3:
            with wire(Z3, TB[3], TB[4]):
                with wire(Or(Z3, LS19.no), LS20.no): load(R14)
""",
    "an Or from a name alone in a header, over three blocks": """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    R1 = ControlRelay("R1")
    LS1 = LimitSwitch("LS1")
    R2 = ControlRelay("R2")
    R3 = ControlRelay("R3")
    LS2 = LimitSwitch("LS2")
    R4 = ControlRelay("R4")
    R5 = ControlRelay("R5").spare("contact")
    R6 = ControlRelay("R6").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R2)
    with power(P, ret=N1):
        with wire(LS2.no) as X2: load(R4)
    with power(P, ret=N1):
        load(R1)
        with wire(X1) as Z1:
            with wire(R1.contact) as Z2: ...
            with wire(Or(R2.contact, X2, R3.contact), Or(And(Z1, Or(Z1, R4.contact)), Z1)) as Z3: ...
    with power(P, ret=N1):
        load(R6)
    with power(Z2, ret=N1): load(R3)
    with power(Z3, ret=N1): load(R5)
""",
    # The check missed the rail name when the test took it away.
    "a name after a terminal that a supply output feeds": """\
from ferrule import *
from ferrule.hardware.generic import *

PE = Rail.earth("PE")
P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
with Location("Main"):
    PWS1 = PowerSupply("PWS1", phases=3).pin(Earth, PE)
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    TB = Strip("TB", T=Terminals(1, wires=4))
DC, DC0 = PWS1.pos("24vdc"), PWS1.neg("0vdc")
with Sheet("S"):
    with power(L1, L2, L3): load(PWS1)
    with power(DC, ret=DC0):
        with wire(TB[1]) as Z1:
            load(R1)
    with power(Z1, ret=N1): load(R2)
""",
    "an Or with a branch of no pins before an Or that takes its line in on no branch": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    LS2 = LimitSwitch("LS2")
    R3 = ControlRelay("R3").spare("contact")
    CB1 = Breaker("CB1", poles=3)
    LS3 = LimitSwitch("LS3")
    R4 = ControlRelay("R4").spare("contact")
    R5 = ControlRelay("R5").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS2.no) as X2: load(R3)
    with power(P, ret=N1):
        with wire(LS3.no) as X3: load(R4)
    with power(P, ret=N1):
        with wire(Or(X1, X1)) as Z1: ...
    with power(P, ret=N1):
        with wire(Or(X2, CB1), Or(X3, X1)) as Z2: ...
    with power(Z1, ret=N1): load(R2)
    with power(Z2, ret=N1): load(R5)
""",
    "a block with a ret= above a block that starts from the same rail": """from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R2.pin(Return, N1)
with Sheet("S"):
    with power(P, ret=N1): load(R1)
    with power(P): load(R2)
""",
    # The build leaves the header of the row under the Or empty, because a named point stands
    # in it. The loads of that row stood beside the Or's second branch, over its lines.
    "loads of a row with an empty header under an Or of two branches": """from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    CB3 = Breaker("CB3", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
        with wire(CB2, Or(T1, CB3)):
            with wire(T1):
                load(MTR1)
                load(MTR2)
                load(MTR3)
""",
    # LS3:14>LS8:13 runs through the names X2 to LS8:13, the first pin of the Or's first branch.
    # Its way went from X2 to X4 on one run and on to LS8:13 on another. The two runs share the
    # line into the split, so the wire stood on that line as on a spur, with three legs at the
    # split. Hypothesis seed 177316195191229221435684803104269212595.
    "a wire from a name in a branch of an Or to the first pin of the branch above it": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    R4 = ControlRelay("R4").spare("contact")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    R5 = ControlRelay("R5").spare("contact")
    LS6 = LimitSwitch("LS6")
    R6 = ControlRelay("R6").spare("contact")
    LS7 = LimitSwitch("LS7")
    LS8 = LimitSwitch("LS8")
    LS9 = LimitSwitch("LS9")
    R7 = ControlRelay("R7").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS3.no) as X2: load(R4)
    with power(P, ret=N1):
        with wire(LS5.no) as X3: load(R5)
    with power(P, ret=N1):
        with wire(LS6.no) as X4: load(R6)
    with power(X1, ret=N1):
        with wire(R1.contact) as Z1: ...
        load(R3)
    with power(X1, ret=N1):
        with wire(LS2.no, Or(X2, And(Or(X1, LS4.no, X3), Or(X4, LS7.no)))):
            with wire(Or(And(LS8.no, LS9.no), X2)) as Z2: ...
    with power(Z1, ret=N1): load(R2)
    with power(Z2, ret=N1): load(R7)
""",
    "a Return pin through a terminal to the ret= of another block, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    TB = Strip("TB", T=Terminals(40, wires=4), N=Bank(8))
with Sheet("S"):
    with power(P):
        load(R1)
    with power(P, ret=N1):
        load(R2)
    R1.pin(Return, And(TB[1], N1))
""",
    "a terminal on one Return line that the name of another lists, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    R5 = ControlRelay("R5").spare("contact")
    R8 = ControlRelay("R8").spare("contact")
    TB = Strip("TB", T=Terminals(40, wires=4), N=Bank(8))
with Sheet("S"):
    with power(P, ret=N1):
        load(R1)
        with wire(Or(LS1.no, LS2.no)): load(R2)
        load(R3)
    with power(P):
        load(R5)
    with power(P):
        load(R8)
    R3.pin(Return, And(LS1.no, N1))
    R5.pin(Return, And(LS2.no, TB[1], N1))
    R8.pin(Return, And(LS3.no, LS2.no, N1))
""",
}


# Two lines of the pen draw one level step in each drawing of `OVERLAPS`. When the stamps
# were put on lines, a wire stood on both, so it stood on a spur with three legs where they
# parted. A step is now one link, set once. A review found them by
# rewriting the drawing of `FOUND` that Hypothesis gave
# (seed 177316195191229221435684803104269212595).
OVERLAPS = {
    "an And of a name over an Or of an Or, an And and a name, into a block of an Or": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    R4 = ControlRelay("R4").spare("contact")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    R5 = ControlRelay("R5").spare("contact")
    LS6 = LimitSwitch("LS6")
    R6 = ControlRelay("R6").spare("contact")
    LS7 = LimitSwitch("LS7")
    LS8 = LimitSwitch("LS8")
    LS9 = LimitSwitch("LS9")
    R7 = ControlRelay("R7").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS3.no) as X2: load(R4)
    with power(P, ret=N1):
        with wire(LS5.no) as X3: load(R5)
    with power(P, ret=N1):
        with wire(LS6.no) as X4: load(R6)
    with power(X1, ret=N1):
        with wire(R1.contact) as Z1: ...
        load(R3)
    with power(X1, ret=N1):
        with wire(LS2.no, And(X1, Or(Or(X3, LS9.no, X3), And(X1, X4, X4), X2))):
            with wire(And(Or(X3, X4, X3), LS4.no)) as Z2: ...
    with power(Z1, ret=N1): load(R2)
    with power(Z2, ret=N1): load(R7)
""",
    "an And of a name over an Or of an Or, a name and an Or, into a block of a name": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    R4 = ControlRelay("R4").spare("contact")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    R5 = ControlRelay("R5").spare("contact")
    LS6 = LimitSwitch("LS6")
    R6 = ControlRelay("R6").spare("contact")
    LS7 = LimitSwitch("LS7")
    LS8 = LimitSwitch("LS8")
    LS9 = LimitSwitch("LS9")
    R7 = ControlRelay("R7").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS3.no) as X2: load(R4)
    with power(P, ret=N1):
        with wire(LS5.no) as X3: load(R5)
    with power(P, ret=N1):
        with wire(LS6.no) as X4: load(R6)
    with power(X1, ret=N1):
        with wire(R1.contact) as Z1: ...
        load(R3)
    with power(X1, ret=N1):
        with wire(LS2.no, And(X1, Or(Or(X3, LS8.no, X2), X4, Or(LS4.no, X1)), X2)):
            with wire(X3) as Z2: ...
    with power(Z1, ret=N1): load(R2)
    with power(Z2, ret=N1): load(R7)
""",
    "an And of a name over an Or of an Or of one name twice, into a block of one switch": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    R4 = ControlRelay("R4").spare("contact")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    R5 = ControlRelay("R5").spare("contact")
    LS6 = LimitSwitch("LS6")
    R6 = ControlRelay("R6").spare("contact")
    LS7 = LimitSwitch("LS7")
    LS8 = LimitSwitch("LS8")
    LS9 = LimitSwitch("LS9")
    R7 = ControlRelay("R7").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS3.no) as X2: load(R4)
    with power(P, ret=N1):
        with wire(LS5.no) as X3: load(R5)
    with power(P, ret=N1):
        with wire(LS6.no) as X4: load(R6)
    with power(X1, ret=N1):
        with wire(R1.contact) as Z1: ...
        load(R3)
    with power(X1, ret=N1):
        with wire(LS2.no, And(X2, Or(Or(X3, X3), X4, X2))):
            with wire(LS9.no) as Z2: ...
    with power(Z1, ret=N1): load(R2)
    with power(Z2, ret=N1): load(R7)
""",
}


_HEAD = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *

MAIN = Location("Main")
P, N1, N2 = Rail.supply("P", "N1", "N2")
"""
_MODULE = (
    _HEAD
    + """\
with MAIN:
    F1 = Fuse("F1")
    R5 = RS4N_DE("R5")
    R5.spare("1", "2", "3", "4", "5", "6", "7", "8", "9", "11", "12")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R5.pin("13..16", R1["A1"], jumpered=True)
with Sheet("S"):
    with power(P): feed(F1)
"""
)
_FROM_THE_PIN = '    with power(R5["14"], ret=N1): load(R1)\n'
_ROW_OF_THE_PIN = "    with power(F1, ret=N1):\n        with wire(R5.ch[2]): load(R2)\n"
_STRIP = (
    _HEAD
    + """\
with MAIN:
    TB = Strip("TB", T=Terminals(4))
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("S"):
"""
)
_FROM_THE_TERMINAL = "    with power(TB[1], ret=N1): load(R2)\n"
_ROW_OF_THE_TERMINAL = "    with power(P, ret=N1):\n        with wire(LS1.no, TB[1]): load(R1)\n"

ORDERS = {
    "a block from a pin of a relay module": (
        _MODULE + _FROM_THE_PIN + _ROW_OF_THE_PIN,
        _MODULE + _ROW_OF_THE_PIN + _FROM_THE_PIN,
    ),
    "a block from a terminal": (
        _STRIP + _FROM_THE_TERMINAL + _ROW_OF_THE_TERMINAL,
        _STRIP + _ROW_OF_THE_TERMINAL + _FROM_THE_TERMINAL,
    ),
}

_RING = (
    _HEAD
    + """\
with MAIN:
    TB = Strip("TB", T=Terminals(8))
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
with Sheet("S"):
"""
)


def _from(start: int, switch: int, end: int) -> str:
    return (
        f"    with power(TB[{start}], ret=N1):\n"
        f"        with wire(LS{switch}.no, TB[{end}]): load(R{switch})\n"
    )


RINGS = {
    "a block from a terminal of its own row": _RING + _from(1, 1, 1),
    "two blocks, each from a terminal of the other's row": _RING + _from(1, 1, 2) + _from(2, 2, 1),
    "three blocks in a ring": _RING + _from(1, 1, 2) + _from(2, 2, 3) + _from(3, 3, 1),
}


def _rewrite(a: str, b: str) -> str:
    """Return the drawing of `FOUND` whose rows H1 and m3 rewrote, with *a* and *b* for its wires."""
    base = FOUND["a wire from a name in a branch of an Or to the first pin of the branch above it"]
    first, second = (
        "LS2.no, Or(X2, And(Or(X1, LS4.no, X3), Or(X4, LS7.no)))",
        "Or(And(LS8.no, LS9.no), X2)",
    )
    assert first in base and second in base
    return base.replace(first, a).replace(second, b)


REWRITES = {
    "H1 rewritten, 2": _rewrite(
        "LS2.no, Or(Or(Or(X3, X2), X1), Or(And(LS4.no, X1), Or(X1, LS7.no, X2), Or(X1, X4)))",
        "Or(LS9.no, And(X1, X1))",
    ),
    "H1 rewritten, 26": _rewrite(
        "LS2.no, And(X1, Or(Or(X3, X2, X2), Or(X2, X1), Or(LS9.no, X2)))", "LS8.no"
    ),
    "H1 rewritten, 27": _rewrite(
        "LS2.no, Or(Or(X4, Or(X1, X2, X3), Or(LS4.no, LS7.no, X2)), And(And(X4, X2, X2), Or(X4, X2, X3)))",
        "Or(Or(X4, X3), X3, And(X2, X2, X4))",
    ),
    "H1 rewritten, 55": _rewrite(
        "LS2.no, And(Or(And(X2, X4), Or(LS4.no, X4), Or(X4, LS9.no, X2)), X4)", "X4"
    ),
}
"""Rewrites of the rows of H1 and m3, where a search that kept one way to each place took a
longer way than the shortest. The number is the seed of the review's rewrite."""


ORACLE = {
    # The second sheet draws V1 of PLC1, which several rows share, for the wire from TB2-1
    # only. A check that let any shared pin pass another wire missed a stamp taken away here.
    "a pin of a PLC that two sheets share, with a terminal into it": 'from ferrule import *\nfrom ferrule.hardware.generic import *\nfrom ferrule.hardware.automationdirect import *\nMAIN = Location("Main")\nP, N1, N2 = Rail.supply("P", "N1", "N2")\nPE = Rail.earth("PE")\nwith MAIN:\n    TB = Strip("TB", P=Bank(8), N=Bank(4))\n    TB2 = Strip("TB2", T=Terminals(8))\n    PLC1 = C0_10DD2E_D("PLC1", "PLC").pin(Earth, PE)\n    R1 = ControlRelay("R1").spare("contact")\n    R2 = ControlRelay("R2").spare("contact")\n    R3 = ControlRelay("R3").spare("contact")\nwith Sheet("S"):\n    with power(P): feed(TB.P)\n    with power(TB.P, ret=N1):\n        with wire(PLC1.y[1]): load(R1)\nwith Sheet("T"):\n    with power(TB.P, ret=N1):\n        with wire(PLC1.y[2]): load(R2)\n        with wire(TB2[1], PLC1.y[3]): load(R3)\n',
    # Page 2.1 draws TB-11 and V2 of PLC1, and the wire between them runs from TB-11 to the
    # arrow of the cut: V2 takes it on page 2.2. The page draws V2 for another wire.
    "a wire from a terminal to a shared pin of a PLC on the next page": 'from ferrule.hardware.automationdirect import *\nfrom ferrule import *\nfrom ferrule.hardware.generic import *\nMAIN = Location("Main")\nP, N1, N2 = Rail.supply("P", "N1", "N2")\nwith MAIN:\n    TB = Strip("TB", P=Bank(80), N=Bank(4))\n    TB2 = Strip("TB2", T=Terminals(8))\n    PLC1 = C0_10DD2E_D("PLC1", "PLC").spare()\n    R1 = ControlRelay("R1").spare("contact")\n    R2 = ControlRelay("R2").spare("contact")\n    R3 = ControlRelay("R3").spare("contact")\n    R4 = ControlRelay("R4").spare("contact")\n    R5 = ControlRelay("R5").spare("contact")\n    R6 = ControlRelay("R6").spare("contact")\n    R7 = ControlRelay("R7").spare("contact")\n    R8 = ControlRelay("R8").spare("contact")\n    R9 = ControlRelay("R9").spare("contact")\n    R10 = ControlRelay("R10").spare("contact")\n    R11 = ControlRelay("R11").spare("contact")\n    R12 = ControlRelay("R12").spare("contact")\n    R13 = ControlRelay("R13").spare("contact")\n    R14 = ControlRelay("R14").spare("contact")\n    R15 = ControlRelay("R15").spare("contact")\n    R16 = ControlRelay("R16").spare("contact")\n    R17 = ControlRelay("R17").spare("contact")\n    R18 = ControlRelay("R18").spare("contact")\n    R19 = ControlRelay("R19").spare("contact")\n    LS1 = LimitSwitch("LS1")\n    LS2 = LimitSwitch("LS2")\n    LS3 = LimitSwitch("LS3")\n    LS4 = LimitSwitch("LS4")\n    LS5 = LimitSwitch("LS5")\n    LS6 = LimitSwitch("LS6")\n    LS7 = LimitSwitch("LS7")\n    LS8 = LimitSwitch("LS8")\n    LS9 = LimitSwitch("LS9")\n    LS10 = LimitSwitch("LS10")\n    LS11 = LimitSwitch("LS11")\n    LS12 = LimitSwitch("LS12")\n    LS13 = LimitSwitch("LS13")\n    LS14 = LimitSwitch("LS14")\nwith Sheet("S"):\n    with power(P): feed(TB.P)\n    with power(TB.P, ret=N1):\n        with wire(TB2[1], PLC1.y[1]): load(R1)\n        with wire(TB2[2], PLC1.y[2]): load(R2)\n        load(R3)\n        with wire(PLC1.y[3]): load(R4)\n        sense(PLC1.x[1])\n        with wire(LS1.no): load(R5)\n        with power(TB.P):\n            with wire(LS2.no): load(R6)\n        with wire(LS3.no): load(R7)\n        with wire(Or(And(LS4.no, LS5.no), LS6.no, And(LS7.no, LS8.no))): load(R8)\n        with wire(LS9.no): load(R9)\n        with power(TB.P, ret=N2):\n            with wire(Or(LS10.no, LS11.no, LS12.no)): load(R10)\n            feed(TB2[3])\n        with power(TB.P):\n            with wire(TB2[4], PLC1.y[4]): load(R11)\n            with power(TB.P):\n                with wire(LS13.no): load(R12)\n                load(R13)\n            with wire(TB2[5], PLC1.y[5]): load(R14)\n        with power(TB.P, ret=N2):\n            with wire(PLC1.y[6]): load(R15)\n            with power(TB.P):\n                with wire(LS14.no): load(R16)\n                load(R17)\n        load(R18)\n        load(R19)\n',
    # Page 2.1 starts each return to N1 at a name that the cut added. Taking one of those
    # wires off the page's links leaves a run that still checks on the page alone; only the
    # count of its links over both pages finds it (`count_faults`).
    "twenty-one loads from a bank, cut onto a second page": 'from ferrule.hardware.automationdirect import *\nfrom ferrule import *\nfrom ferrule.hardware.generic import *\nMAIN = Location("Main")\nP, N1, N2 = Rail.supply("P", "N1", "N2")\nwith MAIN:\n    TB = Strip("TB", P=Bank(80), N=Bank(4))\n    TB2 = Strip("TB2", T=Terminals(8))\n    PLC1 = C0_10DD2E_D("PLC1", "PLC").spare()\n    R1 = ControlRelay("R1").spare("contact")\n    R2 = ControlRelay("R2").spare("contact")\n    R3 = ControlRelay("R3").spare("contact")\n    R4 = ControlRelay("R4").spare("contact")\n    R5 = ControlRelay("R5").spare("contact")\n    R6 = ControlRelay("R6").spare("contact")\n    R7 = ControlRelay("R7").spare("contact")\n    R8 = ControlRelay("R8").spare("contact")\n    R9 = ControlRelay("R9").spare("contact")\n    R10 = ControlRelay("R10").spare("contact")\n    R11 = ControlRelay("R11").spare("contact")\n    R12 = ControlRelay("R12").spare("contact")\n    R13 = ControlRelay("R13").spare("contact")\n    R14 = ControlRelay("R14").spare("contact")\n    R15 = ControlRelay("R15").spare("contact")\n    R16 = ControlRelay("R16").spare("contact")\n    R17 = ControlRelay("R17").spare("contact")\n    R18 = ControlRelay("R18").spare("contact")\n    R19 = ControlRelay("R19").spare("contact")\n    R20 = ControlRelay("R20").spare("contact")\n    R21 = ControlRelay("R21").spare("contact")\nwith Sheet("S"):\n    with power(P): feed(TB.P)\n    with power(TB.P, ret=N1):\n        load(R1)\n        load(R2)\n        load(R3)\n        load(R4)\n        load(R5)\n        load(R6)\n        load(R7)\n        load(R8)\n        load(R9)\n        load(R10)\n        load(R11)\n        load(R12)\n        load(R13)\n        load(R14)\n        load(R15)\n        load(R16)\n        load(R17)\n        load(R18)\n        load(R19)\n        load(R20)\n        load(R21)\n',
}
"""Drawings that the checks of the stamps (`tests/stamps.py`) got wrong, found by review."""


# ── Leftover pins and spare cores ─────────────────────────────────────

# The places on the I/O connector of PLC1, a C0-10DD2E-D. Place 11 is empty.
_PLACES = "C1 X1 X2 X3 X4 C2 X5 X6 X7 X8 - V1 Y1 Y2 Y3 Y4 V2 Y5 Y6 C0".split()


def leftover(*sheets: str, numbers: Sequence[int] = (), extra: str = "") -> str:
    """Return a drawing of a card on a ZIPLink cable, with a row for each point of each of *sheets*.

    Each of *sheets* lists the points that its rows use, such as "X1 Y2". A `.pin()`
    puts the commons C0, C1 and C2 on N, and no row uses them. *numbers* holds the number of
    each sheet, or nothing for 2, 3 and so on. *extra* is more text at the end of the file.
    """
    rows = [(k, point) for k, points in enumerate(sheets) for point in points.split()]
    used = {point for _, point in rows}
    used |= {"V1" if int(p[1]) < 5 else "V2" for p in used if p[0] == "Y"}
    free = [
        pin
        for pin in (*_PLACES[:10], *_PLACES[11:], "24vdc", "0V", "ETH")
        if pin[0] != "C" and pin not in used
    ]
    text = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *

P, N = Rail.supply("P", "N", volts="24vdc")
PE = Rail.earth("PE")
PANEL, FIELD = Location("Panel"), Location("Field")
with PANEL:
    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE).pin({"C1": N, "C2": N, "C0": N})
    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])
"""
    for i, (_, point) in enumerate(rows):
        kind = 'LimitSwitch("S{i}")' if point[0] == "X" else 'ControlRelay("S{i}").spare("contact")'
        text += f"    S{i} = {kind.format(i=i)}\n"
    text += f"PLC1.spare({', '.join(map(repr, free))})\n"
    for k in range(len(sheets)):
        number = f", number={numbers[k]}" if numbers else ""
        text += f'with Sheet("Sheet {k}"{number}):\n    with power(P, ret=N):\n'
        for i, (on, point) in enumerate(rows):
            if on == k and point[0] == "X":
                text += f"        with wire(S{i}.no): sense(PLC1.x[{point[1]}])\n"
            elif on == k:
                text += f"        with wire(PLC1.y[{point[1]}]): load(S{i})\n"
    return text + extra


def _left(drawn: str) -> str:
    """Return the places on the connector without those of *drawn*, in order."""
    return " ".join(pin for pin in _PLACES if pin not in drawn.split())


# Each drawing with the places that no row uses, by the number of the sheet that draws them.
LEFTOVERS: dict[str, tuple[str, dict[int, str]]] = {
    "one sheet": (leftover("X3 Y2"), {2: _left("X3 V1 Y2")}),
    "one sheet, with no row on an output": (leftover("X3"), {2: _left("X3")}),
    "one sheet, with no row on an input": (leftover("Y5"), {2: _left("V2 Y5")}),
    "the inputs and the outputs on two sheets": (
        leftover("X1 X2 X3 X4 X5 X6", "Y1 Y2 Y3 Y4"),
        {2: "C1 C2 X7 X8", 3: "- V2 Y5 Y6 C0"},
    ),
    "the outputs before the inputs": (
        leftover("Y1 Y2 Y3 Y4", "X1 X2 X3 X4 X5 X6"),
        {3: "C1 C2 X7 X8", 2: "- V2 Y5 Y6 C0"},
    ),
    # C2 is as far from X4 as from X5, and X2 as far from X1 as from X3.
    "a tie, with the earlier pin on the first sheet": (
        leftover("X1 X4", "X3 X5"),
        {2: "C1 X2 C2", 3: _left("C1 X1 X2 X3 X4 C2 X5")},
    ),
    "a tie, with the earlier pin on the second sheet": (
        leftover("X3 X5", "X1 X4"),
        {3: "C1 X2 C2", 2: _left("C1 X1 X2 X3 X4 C2 X5")},
    ),
    "a point near each end of the connector": (
        leftover("Y6", "X1"),
        {3: "C1 X2 X3 X4 C2 X5 X6 X7", 2: "X8 - V1 Y1 Y2 Y3 Y4 Y5 C0"},
    ),
    "an input on two sheets": (
        leftover("Y1", "X1 X8", "X1"),
        {3: "C1 X2 X3 X4 C2 X5 X6 X7 -", 2: "Y2 Y3 Y4 V2 Y5 Y6 C0"},
    ),
    "three sheets": (
        leftover("X2", "X7", "Y3"),
        {2: "C1 X1 X3 X4 C2", 3: "X5 X6 X8", 4: "- Y1 Y2 Y4 V2 Y5 Y6 C0"},
    ),
    "three sheets, each with both kinds": (
        leftover("X2 Y1", "X7 Y4", "X4 Y6"),
        {2: "C1 X1 X3 - Y2", 3: "X6 X8 Y3", 4: "C2 X5 Y5 C0"},
    ),
}

# Two rows on cores of a cable of six. A `show=` can list the cable, and `.spare()` can give a
# core a note.
_CABLE = """\
from ferrule import *
from ferrule.hardware.generic import *

P, N = Rail.supply("P", "N", volts="24vdc")
PANEL, FIELD = Location("Panel"), Location("Field")
with PANEL:
    TB1 = Strip("TB1", T=Terminals(8, wires=4))
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with FIELD:
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
W1 = Cable("W1", cores=6, ends=(PANEL, FIELD)){note}
with Sheet("Rows"{rows}):
    with power(P, ret=N):
{first}{second}{last}
"""
_ONE = "        with wire(TB1[1], W1[1], LS1.no, W1[2]): load(R1)\n"
_TWO = "        with wire(TB1[2], W1[3], LS2.no, W1[4]): load(R2)\n"
_AGAIN = '    pass\nwith Sheet("More"):\n    with power(P, ret=N):\n'
_NOTE = '.spare(6, note="cut")'
_SHOW = 'with Sheet("Cables", show=[W1]): ...'


def _cable(rows: str = "", second: str = _TWO, note: str = "", last: str = "") -> str:
    return _CABLE.format(rows=rows, first=_ONE, second=second, note=note, last=last)


# Each drawing with the number of the sheet that draws the spare cores of W1, whether that is the
# drawing of the cable, and the cores.
SPARED: dict[str, tuple[str, int, bool, str]] = {
    "a cable that no show= lists": (_cable(), 2, False, "5 6"),
    "a cable that no show= lists, on two sheets": (_cable(second=_AGAIN + _TWO), 2, False, "5 6"),
    "a cable that no show= lists, with a note": (_cable(note=_NOTE), 2, False, "5"),
    "a cable that a later sheet lists": (_cable(last=_SHOW), 3, True, "5 6"),
    "a cable that a later sheet lists, on two sheets": (
        _cable(second=_AGAIN + _TWO, last=_SHOW),
        4,
        True,
        "5 6",
    ),
    "a cable that the sheet of its rows lists": (_cable(rows=", show=[W1]"), 2, True, "5 6"),
    "a cable that a later sheet lists, with a note": (_cable(note=_NOTE, last=_SHOW), 3, True, "5"),
}
