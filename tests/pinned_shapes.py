"""Drawings that an earlier layout drew wrong, each as the text of its file.

A seeded generator found most of them. The strategy in `random_shapes.py`
has taken its place, and `make test-hypothesis` found others. A review
found one, and an issue reported one. Each name says why that layout
failed, and which seed gave the drawing, or that Hypothesis, a review or
the issue did. `test_shapes.py` draws each of them on the grid.
"""

# The 0 V lead of the sensor is a Return pin that no row draws, so a stub draws it. The page
# named the bank's rail "TB1 / 0vdc", which gives no terminal, and drew no wire to TB1-1.
SENSOR_TO_A_BANK = """\
from ferrule import *
from ferrule.hardware.automationdirect import C0_10DD2E_D
from ferrule.hardware.generic import PowerSupply, Sensor

with Location("Panel"):
    L, N = Rail.supply("L", neutral="N", volts="120vac")
    PE = Rail.earth("PE")
    PS = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    V24, V0 = PS.pos("24vdc"), PS.neg("0vdc")
    PLC = C0_10DD2E_D("PLC1").pin({("C1", "0V"): V0, "24vdc": V24, Earth: PE}).spare(
        "C2", "C0", "V1", "V2", "X2", "X3", "X4", "X5", "X6", "X7", "X8",
        "Y1", "Y2", "Y3", "Y4", "Y5", "Y6", "ETH",
    )
    TB = Strip("TB1", N=Bank(3))
    PX = Sensor("PX1")
with Sheet("Power"):
    with power(L, ret=N):
        load(PS)
    with power(V0):
        feed(TB.N)
with Sheet("Inputs"):
    with power(V24, ret=TB.N):
        with wire(PX):
            sense(PLC.x[1])
"""

PINNED = {
    "rows in rows that end at one place, seed 11": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    R4 = ControlRelay("R4").spare("contact")
    R5 = ControlRelay("R5").spare("contact")
    R6 = ControlRelay("R6").spare("contact")
    R7 = ControlRelay("R7").spare("contact")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    LS6 = LimitSwitch("LS6")
    LS7 = LimitSwitch("LS7")
    LS8 = LimitSwitch("LS8")
    LS9 = LimitSwitch("LS9")
    R8 = ControlRelay("R8").spare("contact")
    LS10 = LimitSwitch("LS10")
    R9 = ControlRelay("R9").spare("contact")
    R10 = ControlRelay("R10").spare("contact")
    LS11 = LimitSwitch("LS11")
    LS12 = LimitSwitch("LS12")
    R11 = ControlRelay("R11").spare("contact")
    R12 = ControlRelay("R12").spare("contact")
    R13 = ControlRelay("R13").spare("contact")
    LS13 = LimitSwitch("LS13")
    LS14 = LimitSwitch("LS14")
    LS15 = LimitSwitch("LS15")
    LS16 = LimitSwitch("LS16")
    R14 = ControlRelay("R14").spare("contact")
    LS17 = LimitSwitch("LS17")
    LS18 = LimitSwitch("LS18")
    LS19 = LimitSwitch("LS19")
    R15 = ControlRelay("R15").spare("contact")
    LS20 = LimitSwitch("LS20")
    R16 = ControlRelay("R16").spare("contact")
    LS21 = LimitSwitch("LS21")
    LS22 = LimitSwitch("LS22")
    LS23 = LimitSwitch("LS23")
    LS24 = LimitSwitch("LS24")
    LS25 = LimitSwitch("LS25")
    LS26 = LimitSwitch("LS26")
    LS27 = LimitSwitch("LS27")
    LS28 = LimitSwitch("LS28")
    R17 = ControlRelay("R17").spare("contact")
    R18 = ControlRelay("R18").spare("contact")
    R19 = ControlRelay("R19").spare("contact")
    R20 = ControlRelay("R20").spare("contact")
    R21 = ControlRelay("R21").spare("contact")
    TB = Strip("TB", T=Terminals(1, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS9.no) as X2: load(R8)
    with power(P, ret=N1):
        with wire(LS16.no) as X3: load(R14)
    with power(P, ret=N1):
        with wire(LS19.no) as X4: load(R15)
    with power(P, ret=N1):
        with wire(LS20.no) as X5: load(R16)
    with power(P, ret=N1):
        with wire(LS28.no) as X6: load(R17)
    with power(X1, ret=N1):
        with wire(LS2.no):
            with wire(LS3.no) as Z1:
                with wire(X1):
                    load(R2)
                    load(R3)
                    load(R4)
                load(R5)
                load(R6)
            with wire(Or(And(Or(And(X1, LS4.no), And(LS5.no, LS6.no), LS7.no), Or(LS8.no, X2)), X2)) as Z2:
                with wire(LS10.no):
                    load(R9)
            with wire(LS11.no, X2, LS12.no) as Z3:
                with power(Z3):
                    load(R11)
        load(R12)
    with power(X1, ret=N1):
        load(R13)
        with wire(TB[1], Or(And(LS13.no, LS14.no), LS15.no), Or(And(X3, LS17.no), And(Or(LS18.no, X4, X5), Or(X5, LS21.no)), And(Or(LS22.no, LS23.no), LS24.no))) as Z4:
            with wire(Or(Or(LS25.no, And(LS26.no, LS27.no)), X6)) as Z5:
                load(R18)
                load(R19)
    with power(Z1, ret=N1): load(R7)
    with power(Z2, ret=N1): load(R10)
    with power(Z5, ret=N1): load(R20)
    with power(Z4, ret=N1): load(R21)
""",
    "rows in rows that end at one place, seed 112": """\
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
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    R3 = ControlRelay("R3").spare("contact")
    LS6 = LimitSwitch("LS6")
    LS7 = LimitSwitch("LS7")
    R4 = ControlRelay("R4").spare("contact")
    LS8 = LimitSwitch("LS8")
    R5 = ControlRelay("R5").spare("contact")
    LS9 = LimitSwitch("LS9")
    LS10 = LimitSwitch("LS10")
    R6 = ControlRelay("R6").spare("contact")
    LS11 = LimitSwitch("LS11")
    R7 = ControlRelay("R7").spare("contact")
    LS12 = LimitSwitch("LS12")
    LS13 = LimitSwitch("LS13")
    R8 = ControlRelay("R8").spare("contact")
    LS14 = LimitSwitch("LS14")
    LS15 = LimitSwitch("LS15")
    LS16 = LimitSwitch("LS16")
    LS17 = LimitSwitch("LS17")
    LS18 = LimitSwitch("LS18")
    LS19 = LimitSwitch("LS19")
    R9 = ControlRelay("R9").spare("contact")
    R10 = ControlRelay("R10").spare("contact")
    R11 = ControlRelay("R11").spare("contact")
    LS20 = LimitSwitch("LS20")
    R12 = ControlRelay("R12").spare("contact")
    R13 = ControlRelay("R13").spare("contact")
    R14 = ControlRelay("R14").spare("contact")
    R15 = ControlRelay("R15").spare("contact")
    R16 = ControlRelay("R16").spare("contact")
    LS21 = LimitSwitch("LS21")
    LS22 = LimitSwitch("LS22")
    LS23 = LimitSwitch("LS23")
    R17 = ControlRelay("R17").spare("contact")
    LS24 = LimitSwitch("LS24")
    LS25 = LimitSwitch("LS25")
    LS26 = LimitSwitch("LS26")
    LS27 = LimitSwitch("LS27")
    LS28 = LimitSwitch("LS28")
    R18 = ControlRelay("R18").spare("contact")
    LS29 = LimitSwitch("LS29")
    R19 = ControlRelay("R19").spare("contact")
    LS30 = LimitSwitch("LS30")
    R20 = ControlRelay("R20").spare("contact")
    LS31 = LimitSwitch("LS31")
    LS32 = LimitSwitch("LS32")
    LS33 = LimitSwitch("LS33")
    LS34 = LimitSwitch("LS34")
    LS35 = LimitSwitch("LS35")
    LS36 = LimitSwitch("LS36")
    R21 = ControlRelay("R21").spare("contact")
    R22 = ControlRelay("R22").spare("contact")
    R23 = ControlRelay("R23").spare("contact")
    R24 = ControlRelay("R24").spare("contact")
    R25 = ControlRelay("R25").spare("contact")
    LS37 = LimitSwitch("LS37")
    LS38 = LimitSwitch("LS38")
    LS39 = LimitSwitch("LS39")
    LS40 = LimitSwitch("LS40")
    LS41 = LimitSwitch("LS41")
    R26 = ControlRelay("R26").spare("contact")
    R27 = ControlRelay("R27").spare("contact")
    R28 = ControlRelay("R28").spare("contact")
    R29 = ControlRelay("R29").spare("contact")
    TB = Strip("TB", T=Terminals(5, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS5.no) as X2: load(R3)
    with power(P, ret=N1):
        with wire(LS7.no) as X3: load(R4)
    with power(P, ret=N1):
        with wire(LS8.no) as X4: load(R5)
    with power(P, ret=N1):
        with wire(LS10.no) as X5: load(R6)
    with power(P, ret=N1):
        with wire(LS11.no) as X6: load(R7)
    with power(P, ret=N1):
        with wire(LS13.no) as X7: load(R8)
    with power(P, ret=N1):
        with wire(LS23.no) as X8: load(R17)
    with power(P, ret=N1):
        with wire(LS28.no) as X9: load(R18)
    with power(P, ret=N1):
        with wire(LS29.no) as X10: load(R19)
    with power(P, ret=N1):
        with wire(LS30.no) as X11: load(R20)
    with power(P, ret=N1):
        with wire(LS41.no) as X12: load(R26)
    with power(X1):
        load(R2)
        with wire(Or(And(TB[1], LS2.no), LS3.no), TB[2], LS4.no) as Z1:
            with wire(Or(And(X2, LS6.no), X3, And(X4, Or(LS9.no, X5, And(X6, LS12.no))))):
                with wire(Or(And(X7, TB[3]), LS14.no), Or(Or(And(LS15.no, LS16.no), LS17.no), LS18.no), LS19.no) as Z2:
                    load(R9)
                    load(R10)
                with wire(LS20.no, TB[4]):
                    load(R12)
                    load(R13)
            load(R14)
            load(R15)
        with wire(Or(LS21.no, LS22.no), Or(And(X8, Or(And(LS24.no, LS25.no), And(LS26.no, LS27.no))), X9)):
            with wire(X10):
                with wire(Or(Or(And(X11, LS31.no), And(LS32.no, LS33.no), And(LS34.no, LS35.no)), X5), Or(TB[5], And(X8, LS36.no))) as Z3:
                    load(R21)
                load(R23)
            load(R24)
    with power(X1):
        load(R25)
        with wire(Or(LS37.no, Or(LS38.no, LS39.no, LS40.no)), X12) as Z4:
            load(R27)
        load(R29)
    with power(Z2, ret=N1): load(R11)
    with power(Z1, ret=N1): load(R16)
    with power(Z3, ret=N1): load(R22)
    with power(Z4, ret=N1): load(R28)
""",
    "rows in rows that end at one place, seed 412": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    LS2 = LimitSwitch("LS2")
    R2 = ControlRelay("R2").spare("contact")
    LS3 = LimitSwitch("LS3")
    R3 = ControlRelay("R3").spare("contact")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    LS6 = LimitSwitch("LS6")
    LS7 = LimitSwitch("LS7")
    R4 = ControlRelay("R4").spare("contact")
    LS8 = LimitSwitch("LS8")
    LS9 = LimitSwitch("LS9")
    R5 = ControlRelay("R5").spare("contact")
    LS10 = LimitSwitch("LS10")
    LS11 = LimitSwitch("LS11")
    LS12 = LimitSwitch("LS12")
    LS13 = LimitSwitch("LS13")
    R6 = ControlRelay("R6").spare("contact")
    LS14 = LimitSwitch("LS14")
    R7 = ControlRelay("R7").spare("contact")
    LS15 = LimitSwitch("LS15")
    R8 = ControlRelay("R8").spare("contact")
    R9 = ControlRelay("R9").spare("contact")
    R10 = ControlRelay("R10").spare("contact")
    R11 = ControlRelay("R11").spare("contact")
    LS16 = LimitSwitch("LS16")
    R12 = ControlRelay("R12").spare("contact")
    TB = Strip("TB", T=Terminals(4, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS3.no) as X2: load(R3)
    with power(P, ret=N1):
        with wire(LS7.no) as X3: load(R4)
    with power(P, ret=N1):
        with wire(LS13.no) as X4: load(R6)
    with power(P, ret=N1):
        with wire(LS14.no) as X5: load(R7)
    with power(X1, ret=N1):
        with wire(LS2.no):
            with wire(X1):
                load(R2)
                with wire(Or(And(TB[1], TB[2]), X2), Or(LS4.no, And(X1, Or(And(LS5.no, LS6.no), And(X3, LS8.no))), TB[3]), LS9.no):
                    load(R5)
            with wire(LS10.no, TB[4], Or(And(LS11.no, LS12.no), X2, X4)):
                with wire(X5, LS15.no) as Z1:
                    load(R8)
                    load(R9)
                    load(R10)
                with wire(LS16.no):
                    load(R12)
    with power(Z1, ret=N1): load(R11)
""",
    "a name inside a header, seed 13": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    LS6 = LimitSwitch("LS6")
    LS7 = LimitSwitch("LS7")
    LS8 = LimitSwitch("LS8")
    LS9 = LimitSwitch("LS9")
    LS10 = LimitSwitch("LS10")
    LS11 = LimitSwitch("LS11")
    LS12 = LimitSwitch("LS12")
    LS13 = LimitSwitch("LS13")
    LS14 = LimitSwitch("LS14")
    R1 = ControlRelay("R1").spare("contact")
    LS15 = LimitSwitch("LS15")
    LS16 = LimitSwitch("LS16")
    LS17 = LimitSwitch("LS17")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    R4 = ControlRelay("R4").spare("contact")
    LS18 = LimitSwitch("LS18")
    R5 = ControlRelay("R5").spare("contact")
    R6 = ControlRelay("R6").spare("contact")
    LS19 = LimitSwitch("LS19")
    LS20 = LimitSwitch("LS20")
    R7 = ControlRelay("R7").spare("contact")
    LS21 = LimitSwitch("LS21")
    LS22 = LimitSwitch("LS22")
    LS23 = LimitSwitch("LS23")
    LS24 = LimitSwitch("LS24")
    LS25 = LimitSwitch("LS25")
    LS26 = LimitSwitch("LS26")
    R8 = ControlRelay("R8").spare("contact")
    LS27 = LimitSwitch("LS27")
    LS28 = LimitSwitch("LS28")
    LS29 = LimitSwitch("LS29")
    LS30 = LimitSwitch("LS30")
    R9 = ControlRelay("R9").spare("contact")
    LS31 = LimitSwitch("LS31")
    LS32 = LimitSwitch("LS32")
    LS33 = LimitSwitch("LS33")
    R10 = ControlRelay("R10").spare("contact")
    R11 = ControlRelay("R11").spare("contact")
    LS34 = LimitSwitch("LS34")
    LS35 = LimitSwitch("LS35")
    R12 = ControlRelay("R12").spare("contact")
    R13 = ControlRelay("R13").spare("contact")
    TB = Strip("TB", T=Terminals(1, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS14.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS18.no) as X2: load(R5)
    with power(P, ret=N1):
        with wire(LS20.no) as X3: load(R7)
    with power(P, ret=N1):
        with wire(LS26.no) as X4: load(R8)
    with power(P, ret=N1):
        with wire(LS30.no) as X5: load(R9)
    with power(P, ret=N1):
        with wire(LS35.no) as X6: load(R12)
    with power(P):
        with wire(Or(LS1.no, And(LS2.no, LS3.no), And(Or(LS4.no, LS5.no, LS6.no), LS7.no))):
            with wire(LS8.no, LS9.no):
                with wire(Or(Or(LS10.no, LS11.no), Or(And(LS12.no, LS13.no), And(X1, LS15.no))), LS16.no, LS17.no) as Z1:
                    load(R2)
                    load(R3)
                with wire(X2):
                    load(R6)
                with wire(LS19.no, Or(And(X3, Or(LS21.no, And(LS22.no, LS23.no))), LS24.no), Or(And(Or(LS25.no, And(X4, LS27.no), LS28.no), Or(X1, LS29.no)), And(X5, Or(LS31.no, And(LS32.no, LS33.no))))):
                    load(R10)
                    load(R11)
            with wire(Or(X4, TB[1]), Or(LS34.no, X6)):
                load(R13)
    with power(Z1, ret=N1): load(R4)
""",
    "a name inside a header, seed 61": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    R1 = ControlRelay("R1").spare("contact")
    LS1 = LimitSwitch("LS1")
    R2 = ControlRelay("R2").spare("contact")
    LS2 = LimitSwitch("LS2")
    R3 = ControlRelay("R3").spare("contact")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    R4 = ControlRelay("R4").spare("contact")
    R5 = ControlRelay("R5").spare("contact")
    LS6 = LimitSwitch("LS6")
    LS7 = LimitSwitch("LS7")
    LS8 = LimitSwitch("LS8")
    R6 = ControlRelay("R6").spare("contact")
    R7 = ControlRelay("R7").spare("contact")
    R8 = ControlRelay("R8").spare("contact")
    LS9 = LimitSwitch("LS9")
    LS10 = LimitSwitch("LS10")
    R9 = ControlRelay("R9").spare("contact")
    LS11 = LimitSwitch("LS11")
    R10 = ControlRelay("R10").spare("contact")
    LS12 = LimitSwitch("LS12")
    R11 = ControlRelay("R11").spare("contact")
    LS13 = LimitSwitch("LS13")
    LS14 = LimitSwitch("LS14")
    LS15 = LimitSwitch("LS15")
    LS16 = LimitSwitch("LS16")
    LS17 = LimitSwitch("LS17")
    LS18 = LimitSwitch("LS18")
    R12 = ControlRelay("R12").spare("contact")
    LS19 = LimitSwitch("LS19")
    LS20 = LimitSwitch("LS20")
    R13 = ControlRelay("R13").spare("contact")
    LS21 = LimitSwitch("LS21")
    LS22 = LimitSwitch("LS22")
    LS23 = LimitSwitch("LS23")
    R14 = ControlRelay("R14").spare("contact")
    TB = Strip("TB", T=Terminals(2, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS2.no) as X1: load(R3)
    with power(P, ret=N1):
        with wire(LS10.no) as X2: load(R9)
    with power(P, ret=N1):
        with wire(LS11.no) as X3: load(R10)
    with power(P, ret=N1):
        with wire(LS18.no) as X4: load(R12)
    with power(P, ret=N1):
        with wire(LS20.no) as X5: load(R13)
    with power(P, ret=N1):
        load(R1)
        with wire(TB[1]) as Z1:
            with wire(LS1.no) as Z2: ...
            with wire(Or(X1, LS3.no)):
                with wire(LS4.no, LS5.no) as Z3:
                    load(R4)
                with wire(LS6.no, LS7.no, LS8.no) as Z4:
                    load(R6)
    with power(P, ret=N1):
        with wire(LS9.no, TB[2], Or(And(X2, X2), And(X3, LS12.no))) as Z5: ...
        with wire(Or(LS13.no, Or(And(LS14.no, LS15.no), LS16.no, LS17.no), And(Or(And(X4, LS19.no), X2, And(X5, LS21.no)), LS22.no)), LS23.no):
            load(R14)
    with power(Z2, ret=N1): load(R2)
    with power(Z3, ret=N1): load(R5)
    with power(Z4, ret=N1): load(R7)
    with power(Z1, ret=N1): load(R8)
    with power(Z5, ret=N1): load(R11)
""",
    "a name inside a header, seed 81": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    CB3 = Breaker("CB3", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    CB4 = Breaker("CB4", poles=3)
    MTR3 = Motor("MTR3").pin(Earth, PE)
    MTR4 = Motor("MTR4").pin(Earth, PE)
    CB5 = Breaker("CB5", poles=3)
    CB6 = Breaker("CB6", poles=3)
    CB7 = Breaker("CB7", poles=3)
    CB8 = Breaker("CB8", poles=3)
    CB9 = Breaker("CB9", poles=3)
    CB10 = Breaker("CB10", poles=3)
    MTR5 = Motor("MTR5").pin(Earth, PE)
    CB11 = Breaker("CB11", poles=3)
    CB12 = Breaker("CB12", poles=3)
    CB13 = Breaker("CB13", poles=3)
    CB14 = Breaker("CB14", poles=3)
    CB15 = Breaker("CB15", poles=3)
    CB16 = Breaker("CB16", poles=3)
    CB17 = Breaker("CB17", poles=3)
    CB18 = Breaker("CB18", poles=3)
    CB19 = Breaker("CB19", poles=3)
    CB20 = Breaker("CB20", poles=3)
    MTR6 = Motor("MTR6").pin(Earth, PE)
    CB21 = Breaker("CB21", poles=3)
    CB22 = Breaker("CB22", poles=3)
    CB23 = Breaker("CB23", poles=3)
    CB24 = Breaker("CB24", poles=3)
    CB25 = Breaker("CB25", poles=3)
    CB26 = Breaker("CB26", poles=3)
    CB27 = Breaker("CB27", poles=3)
    CB28 = Breaker("CB28", poles=3)
    CB29 = Breaker("CB29", poles=3)
    CB30 = Breaker("CB30", poles=3)
    CB31 = Breaker("CB31", poles=3)
    CB32 = Breaker("CB32", poles=3)
    MTR7 = Motor("MTR7").pin(Earth, PE)
    MTR8 = Motor("MTR8").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(6, wires=4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(CB5) as T2: ...
    with power(L1, L2, L3):
        with wire(CB9) as T3: ...
    with power(L1, L2, L3):
        with wire(CB10) as T4: ...
    with power(L1, L2, L3):
        with wire(CB16) as T5: ...
    with power(L1, L2, L3):
        with wire(CB18) as T6: ...
    with power(L1, L2, L3):
        with wire(CB28) as T7: ...
    with power(T1):
        with wire(TB[1, 2, 3], CB2, CB3):
            load(MTR1)
            load(MTR2)
            with wire(CB4) as Z1:
                load(MTR3)
        with wire(Or(And(T1, Or(And(T2, CB6), CB7)), CB8, And(T3, T4))) as Z2: ...
    with power(T1):
        with wire(Or(CB11, T2), Or(And(Or(And(CB12, CB13), CB14), CB15), And(Or(And(T5, CB17), T6, CB19), CB20))) as Z3: ...
        with wire(Or(Or(CB21, And(CB22, CB23), CB24), Or(CB25, CB26)), CB27, Or(TB[4, 5, 6], T3, T7)):
            with wire(Or(CB29, And(Or(CB30, And(T5, CB31)), CB32))):
                load(MTR7)
                load(MTR8)
    with power(Z1): load(MTR4)
    with power(Z2): load(MTR5)
    with power(Z3): load(MTR6)
""",
    "a branch that ends on another point than the join, seed 144": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    TB = Strip("TB", T=Terminals(1, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(Or(TB[1], X1)):
            load(R2)
            load(R3)
""",
    "an or of names after a part, seed 180": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    R1 = ControlRelay("R1").spare("contact")
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    R2 = ControlRelay("R2").spare("contact")
    LS4 = LimitSwitch("LS4")
    R3 = ControlRelay("R3").spare("contact")
    LS5 = LimitSwitch("LS5")
    R4 = ControlRelay("R4").spare("contact")
    LS6 = LimitSwitch("LS6")
    LS7 = LimitSwitch("LS7")
    R5 = ControlRelay("R5").spare("contact")
    LS8 = LimitSwitch("LS8")
    R6 = ControlRelay("R6").spare("contact")
    LS9 = LimitSwitch("LS9")
    LS10 = LimitSwitch("LS10")
    R7 = ControlRelay("R7").spare("contact")
    TB = Strip("TB", T=Terminals(1, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS4.no) as X1: load(R3)
    with power(P, ret=N1):
        with wire(LS5.no) as X2: load(R4)
    with power(P, ret=N1):
        with wire(LS7.no) as X3: load(R5)
    with power(P, ret=N1):
        with wire(LS8.no) as X4: load(R6)
    with power(P, ret=N1):
        load(R1)
        with wire(LS1.no, LS2.no, LS3.no):
            load(R2)
        with wire(TB[1], Or(X1, And(X2, LS6.no), X3), Or(And(X4, LS9.no), X2, And(X4, LS10.no))):
            load(R7)
""",
    "an or of names after a part, seed 352": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    R1 = ControlRelay("R1").spare("contact")
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    R4 = ControlRelay("R4").spare("contact")
    LS5 = LimitSwitch("LS5")
    R5 = ControlRelay("R5").spare("contact")
    R6 = ControlRelay("R6").spare("contact")
    LS6 = LimitSwitch("LS6")
    LS7 = LimitSwitch("LS7")
    R7 = ControlRelay("R7").spare("contact")
    R8 = ControlRelay("R8").spare("contact")
    R9 = ControlRelay("R9").spare("contact")
    TB = Strip("TB", T=Terminals(1, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS2.no) as X1: load(R2)
    with power(P, ret=N1):
        with wire(LS4.no) as X2: load(R4)
    with power(P, ret=N1):
        with wire(LS5.no) as X3: load(R5)
    with power(P, ret=N1):
        load(R1)
        with wire(LS1.no, TB[1], Or(X1, X1)):
            load(R3)
            with wire(Or(LS3.no, X2, X3)):
                load(R6)
                with wire(Or(LS6.no, LS7.no)):
                    load(R7)
                    load(R8)
            load(R9)
""",
    "an or of names after a part, seed 640": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    R1 = ControlRelay("R1").spare("contact")
    LS1 = LimitSwitch("LS1")
    R2 = ControlRelay("R2").spare("contact")
    LS2 = LimitSwitch("LS2")
    R3 = ControlRelay("R3").spare("contact")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    R4 = ControlRelay("R4").spare("contact")
    R5 = ControlRelay("R5").spare("contact")
    TB = Strip("TB", T=Terminals(1, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R2)
    with power(P, ret=N1):
        with wire(LS2.no) as X2: load(R3)
    with power(P, ret=N1):
        with wire(LS5.no) as X3: load(R4)
    with power(P, ret=N1):
        load(R1)
    with power(P, ret=N1):
        with wire(TB[1], Or(And(X1, Or(X2, And(LS3.no, LS4.no))), X3)) as Z1: ...
    with power(Z1, ret=N1): load(R5)
""",
    "a wire that the build names at two places, seed 274": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    TB = Strip("TB", T=Terminals(1, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(Or(X1, And(X1, TB[1]))) as Z1: ...
    with power(Z1, ret=N1): load(R2)
""",
    "a wire that the build names at two places, seed 349": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    LS6 = LimitSwitch("LS6")
    R3 = ControlRelay("R3").spare("contact")
    LS7 = LimitSwitch("LS7")
    LS8 = LimitSwitch("LS8")
    LS9 = LimitSwitch("LS9")
    LS10 = LimitSwitch("LS10")
    LS11 = LimitSwitch("LS11")
    R4 = ControlRelay("R4").spare("contact")
    R5 = ControlRelay("R5").spare("contact")
    R6 = ControlRelay("R6").spare("contact")
    R7 = ControlRelay("R7").spare("contact")
    TB = Strip("TB", T=Terminals(2, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS6.no) as X1: load(R3)
    with power(P, ret=N1):
        with wire(LS1.no, TB[1]):
            with wire(LS2.no, LS3.no, LS4.no):
                with wire(TB[2], LS5.no):
                    load(R1)
                    load(R2)
                with wire(Or(And(X1, Or(And(LS7.no, LS8.no), And(LS9.no, LS10.no), X1)), LS11.no, X1)):
                    load(R4)
                    load(R5)
                    load(R6)
        load(R7)
""",
    "a wire that the build names at two places, seed 361": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    MTR1 = Motor("MTR1").pin(Earth, PE)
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
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
    MTR4 = Motor("MTR4").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB5) as T1: ...
    with power(L1, L2, L3):
        load(MTR1)
        with wire(Or(Or(CB1, CB2, And(CB3, CB4)), T1), CB6, Or(Or(And(CB7, CB8), And(CB9, CB10), T1), T1)):
            load(MTR2)
            load(MTR3)
    with power(L1, L2, L3):
        load(MTR4)
""",
    "a wire that the build names at two places, seed 529": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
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
    CB11 = Breaker("CB11", poles=3)
    CB12 = Breaker("CB12", poles=3)
    CB13 = Breaker("CB13", poles=3)
    CB14 = Breaker("CB14", poles=3)
    CB15 = Breaker("CB15", poles=3)
    CB16 = Breaker("CB16", poles=3)
    CB17 = Breaker("CB17", poles=3)
    CB18 = Breaker("CB18", poles=3)
    CB19 = Breaker("CB19", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
    MTR4 = Motor("MTR4").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(CB2) as T2: ...
    with power(L1, L2, L3):
        with wire(CB4) as T3: ...
    with power(L1, L2, L3):
        with wire(CB6) as T4: ...
    with power(T1):
        with wire(Or(And(T2, CB3), T3), Or(And(CB5, Or(And(T4, CB7), And(CB8, CB9))), CB10), Or(And(Or(T2, T1, CB11), CB12), CB13)) as Z1:
            with wire(Or(T1, CB14, Or(T2, CB15)), Or(CB16, Or(And(CB17, CB18), CB19))):
                load(MTR1)
                load(MTR2)
            load(MTR3)
    with power(Z1): load(MTR4)
""",
    "a wire that the build names at two places, seed 716": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    R1 = ControlRelay("R1").spare("contact")
    LS5 = LimitSwitch("LS5")
    LS6 = LimitSwitch("LS6")
    LS7 = LimitSwitch("LS7")
    R2 = ControlRelay("R2").spare("contact")
    LS8 = LimitSwitch("LS8")
    LS9 = LimitSwitch("LS9")
    LS10 = LimitSwitch("LS10")
    LS11 = LimitSwitch("LS11")
    R3 = ControlRelay("R3").spare("contact")
    R4 = ControlRelay("R4").spare("contact")
    R5 = ControlRelay("R5").spare("contact")
    R6 = ControlRelay("R6").spare("contact")
    R7 = ControlRelay("R7").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS4.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS7.no) as X2: load(R2)
    with power(P, ret=N1):
        with wire(LS11.no) as X3: load(R3)
    with power(P, ret=N1):
        with wire(LS1.no, LS2.no, Or(LS3.no, X1, Or(X1, LS5.no))):
            with wire(Or(And(Or(LS6.no, And(X2, LS8.no)), LS9.no), Or(LS10.no, X3))) as Z1:
                load(R4)
                load(R5)
                load(R6)
    with power(Z1, ret=N1): load(R7)
""",
    "a wire that the build names at two places, seed 865": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    LS3 = LimitSwitch("LS3")
    R3 = ControlRelay("R3").spare("contact")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    R4 = ControlRelay("R4").spare("contact")
    LS6 = LimitSwitch("LS6")
    LS7 = LimitSwitch("LS7")
    R5 = ControlRelay("R5").spare("contact")
    LS8 = LimitSwitch("LS8")
    LS9 = LimitSwitch("LS9")
    R6 = ControlRelay("R6").spare("contact")
    R7 = ControlRelay("R7").spare("contact")
    R8 = ControlRelay("R8").spare("contact")
    R9 = ControlRelay("R9").spare("contact")
    R10 = ControlRelay("R10").spare("contact")
    TB = Strip("TB", T=Terminals(6, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS3.no) as X1: load(R3)
    with power(P, ret=N1):
        with wire(LS5.no) as X2: load(R4)
    with power(P, ret=N1):
        with wire(LS7.no) as X3: load(R5)
    with power(P, ret=N1):
        with wire(LS1.no):
            with wire(LS2.no, TB[1]):
                load(R1)
            load(R2)
        with wire(Or(And(X1, LS4.no), And(X2, TB[2]), And(X1, LS6.no)), Or(And(X1, TB[3]), X1, And(X3, LS8.no))):
            with wire(TB[4], TB[5], LS9.no) as Z1:
                with wire(TB[6]) as Z2:
                    load(R6)
                    load(R7)
            load(R10)
    with power(Z2, ret=N1): load(R8)
    with power(Z1, ret=N1): load(R9)
""",
    "a wire that the build names at two places, seed 905": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
    CB2 = Breaker("CB2", poles=3)
    CB3 = Breaker("CB3", poles=3)
    CB4 = Breaker("CB4", poles=3)
    CB5 = Breaker("CB5", poles=3)
    CB6 = Breaker("CB6", poles=3)
    CB7 = Breaker("CB7", poles=3)
    MTR4 = Motor("MTR4").pin(Earth, PE)
    CB8 = Breaker("CB8", poles=3)
    CB9 = Breaker("CB9", poles=3)
    CB10 = Breaker("CB10", poles=3)
    MTR5 = Motor("MTR5").pin(Earth, PE)
    MTR6 = Motor("MTR6").pin(Earth, PE)
    MTR7 = Motor("MTR7").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(3, wires=4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB2) as T1: ...
    with power(L1, L2, L3):
        with wire(CB4) as T2: ...
    with power(L1, L2, L3):
        with wire(CB6) as T3: ...
    with power(L1, L2, L3):
        with wire(CB9) as T4: ...
    with power(L1, L2, L3):
        with wire(CB1) as Z1:
            load(MTR1)
            with power(Z1):
                load(MTR2)
                load(MTR3)
            with wire(Or(T1, Or(CB3, And(T2, CB5)), And(T3, CB7))):
                load(MTR4)
                with wire(TB[1, 2, 3], Or(And(T1, Or(CB8, T4, CB10)), T4)):
                    load(MTR5)
        load(MTR6)
        load(MTR7)
""",
    "a row too long for the sheet, seed 169": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    LS2 = LimitSwitch("LS2")
    R2 = ControlRelay("R2").spare("contact")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    R3 = ControlRelay("R3").spare("contact")
    LS6 = LimitSwitch("LS6")
    LS7 = LimitSwitch("LS7")
    R4 = ControlRelay("R4").spare("contact")
    LS8 = LimitSwitch("LS8")
    R5 = ControlRelay("R5").spare("contact")
    LS9 = LimitSwitch("LS9")
    LS10 = LimitSwitch("LS10")
    LS11 = LimitSwitch("LS11")
    LS12 = LimitSwitch("LS12")
    LS13 = LimitSwitch("LS13")
    R6 = ControlRelay("R6").spare("contact")
    LS14 = LimitSwitch("LS14")
    LS15 = LimitSwitch("LS15")
    LS16 = LimitSwitch("LS16")
    LS17 = LimitSwitch("LS17")
    LS18 = LimitSwitch("LS18")
    LS19 = LimitSwitch("LS19")
    LS20 = LimitSwitch("LS20")
    LS21 = LimitSwitch("LS21")
    LS22 = LimitSwitch("LS22")
    LS23 = LimitSwitch("LS23")
    LS24 = LimitSwitch("LS24")
    LS25 = LimitSwitch("LS25")
    LS26 = LimitSwitch("LS26")
    LS27 = LimitSwitch("LS27")
    LS28 = LimitSwitch("LS28")
    LS29 = LimitSwitch("LS29")
    R7 = ControlRelay("R7").spare("contact")
    R8 = ControlRelay("R8").spare("contact")
    R9 = ControlRelay("R9").spare("contact")
    LS30 = LimitSwitch("LS30")
    R10 = ControlRelay("R10").spare("contact")
    LS31 = LimitSwitch("LS31")
    LS32 = LimitSwitch("LS32")
    R11 = ControlRelay("R11").spare("contact")
    R12 = ControlRelay("R12").spare("contact")
    R13 = ControlRelay("R13").spare("contact")
    LS33 = LimitSwitch("LS33")
    R14 = ControlRelay("R14").spare("contact")
    LS34 = LimitSwitch("LS34")
    LS35 = LimitSwitch("LS35")
    LS36 = LimitSwitch("LS36")
    LS37 = LimitSwitch("LS37")
    LS38 = LimitSwitch("LS38")
    LS39 = LimitSwitch("LS39")
    LS40 = LimitSwitch("LS40")
    LS41 = LimitSwitch("LS41")
    R15 = ControlRelay("R15").spare("contact")
    R16 = ControlRelay("R16").spare("contact")
    TB = Strip("TB", T=Terminals(3, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS2.no) as X2: load(R2)
    with power(P, ret=N1):
        with wire(LS7.no) as X3: load(R4)
    with power(P, ret=N1):
        with wire(LS8.no) as X4: load(R5)
    with power(P, ret=N1):
        with wire(LS13.no) as X5: load(R6)
    with power(P, ret=N1):
        with wire(LS30.no) as X6: load(R10)
    with power(P, ret=N1):
        with wire(LS33.no) as X7: load(R14)
    with power(P, ret=N1):
        with wire(LS41.no) as X8: load(R15)
    with power(P, ret=N1):
        with wire(Or(And(X1, X2), LS3.no, LS4.no), LS5.no):
            load(R3)
        with wire(Or(X2, And(Or(LS6.no, X3), Or(X4, LS9.no)), LS10.no), LS11.no, TB[1]):
            with wire(LS12.no, Or(And(X5, Or(And(LS14.no, LS15.no), LS16.no)), And(LS17.no, Or(And(LS18.no, LS19.no), LS20.no))), LS21.no):
                with wire(Or(And(LS22.no, LS23.no), TB[2]), Or(And(Or(LS24.no, And(LS25.no, LS26.no), LS27.no), LS28.no), And(X3, LS29.no))):
                    load(R7)
                    load(R8)
                    load(R9)
                with wire(X6, LS31.no, LS32.no):
                    load(R11)
                    load(R12)
                load(R13)
        with wire(Or(And(X7, LS34.no), And(X6, LS35.no), And(LS36.no, Or(And(LS37.no, LS38.no), LS39.no, LS40.no))), X8, TB[3]) as Z1: ...
    with power(Z1, ret=N1): load(R16)
""",
    "a row too long for the sheet, seed 470": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    LS6 = LimitSwitch("LS6")
    LS7 = LimitSwitch("LS7")
    R2 = ControlRelay("R2").spare("contact")
    LS8 = LimitSwitch("LS8")
    LS9 = LimitSwitch("LS9")
    LS10 = LimitSwitch("LS10")
    LS11 = LimitSwitch("LS11")
    LS12 = LimitSwitch("LS12")
    LS13 = LimitSwitch("LS13")
    LS14 = LimitSwitch("LS14")
    LS15 = LimitSwitch("LS15")
    R3 = ControlRelay("R3").spare("contact")
    LS16 = LimitSwitch("LS16")
    R4 = ControlRelay("R4").spare("contact")
    LS17 = LimitSwitch("LS17")
    LS18 = LimitSwitch("LS18")
    R5 = ControlRelay("R5").spare("contact")
    LS19 = LimitSwitch("LS19")
    LS20 = LimitSwitch("LS20")
    LS21 = LimitSwitch("LS21")
    R6 = ControlRelay("R6").spare("contact")
    LS22 = LimitSwitch("LS22")
    LS23 = LimitSwitch("LS23")
    LS24 = LimitSwitch("LS24")
    LS25 = LimitSwitch("LS25")
    R7 = ControlRelay("R7").spare("contact")
    LS26 = LimitSwitch("LS26")
    LS27 = LimitSwitch("LS27")
    LS28 = LimitSwitch("LS28")
    R8 = ControlRelay("R8").spare("contact")
    R9 = ControlRelay("R9").spare("contact")
    R10 = ControlRelay("R10").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS7.no) as X2: load(R2)
    with power(P, ret=N1):
        with wire(LS16.no) as X3: load(R4)
    with power(P, ret=N1):
        with wire(LS18.no) as X4: load(R5)
    with power(P, ret=N1):
        with wire(LS21.no) as X5: load(R6)
    with power(P, ret=N1):
        with wire(LS25.no) as X6: load(R7)
    with power(X1, ret=N1):
        with wire(Or(And(LS2.no, LS3.no), Or(X1, LS4.no), And(LS5.no, LS6.no)), Or(Or(X2, LS8.no), And(Or(LS9.no, LS10.no), X1), And(Or(LS11.no, LS12.no), Or(LS13.no, LS14.no, X2))), LS15.no) as Z1:
            load(R3)
            with wire(Or(X3, And(X2, LS17.no), And(X4, Or(X1, And(LS19.no, LS20.no)))), Or(X1, And(X5, LS22.no)), LS23.no):
                with wire(LS24.no, Or(X6, LS26.no, LS27.no), LS28.no):
                    load(R8)
            with power(Z1, ret=N1):
                load(R9)
                load(R10)
""",
    "names that start an or inside a branch of an or, seed 71": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1").spare("contact")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    LS6 = LimitSwitch("LS6")
    LS7 = LimitSwitch("LS7")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    R4 = ControlRelay("R4").spare("contact")
    LS8 = LimitSwitch("LS8")
    R5 = ControlRelay("R5").spare("contact")
    LS9 = LimitSwitch("LS9")
    LS10 = LimitSwitch("LS10")
    R6 = ControlRelay("R6").spare("contact")
    R7 = ControlRelay("R7").spare("contact")
    LS11 = LimitSwitch("LS11")
    LS12 = LimitSwitch("LS12")
    R8 = ControlRelay("R8").spare("contact")
    R9 = ControlRelay("R9").spare("contact")
    R10 = ControlRelay("R10").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS2.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS7.no) as X2: load(R2)
    with power(P, ret=N1):
        with wire(LS1.no) as Z1:
            with wire(Or(And(Or(And(X1, LS3.no), And(X1, LS4.no)), LS5.no), LS6.no, X2)) as Z2: ...
        with wire(LS8.no):
            load(R5)
            with wire(LS9.no, LS10.no) as Z3: ...
            load(R7)
    with power(P, ret=N1):
        with wire(LS11.no, LS12.no) as Z4:
            load(R8)
        load(R10)
    with power(Z2, ret=N1): load(R3)
    with power(Z1, ret=N1): load(R4)
    with power(Z3, ret=N1): load(R6)
    with power(Z4, ret=N1): load(R9)
""",
    "a part of one line that starts a row of three lines, from Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    LS1 = LimitSwitch("LS1")
    CB2 = Breaker("CB2", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(T1):
        with wire(LS1.no, CB2) as Z1: ...
    with power(T1):
        load(MTR2)
    with power(Z1): load(MTR1)
""",
    "a block from a name of three lines inside a row of one line, from a review": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T3: ...
        with power(L1, ret=N1):
            with wire(LS1.no):
                load(R1)
                with power(T3): load(MTR1)
                load(R2)
""",
    "a rail's name under a pin name of the row above its block, from Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as Z1: ...
        with power(N1, Z1, P): load(MTR1)
    with power(Z1, ret=N1): load(R1)
""",
    "a lead placed after the drop of its own row's end, from Hypothesis": """\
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
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    R3 = ControlRelay("R3").spare("contact")
    R4 = ControlRelay("R4").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(Or(X1, X1)) as Z1: ...
    with power(P, ret=N1):
        with wire(LS2.no):
            with wire(Or(CB1, X1), CB2) as Z2: ...
            load(R4)
    with power(Z1, ret=N1): load(R2)
    with power(Z2, ret=N1): load(R3)
""",
    "a right rail on a pin of a row past the frame that ends at an arrow, from Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    S = [LimitSwitch(f"LS{n}").no for n in range(1, 24)]
    R1, R2, R3, R4, R5 = (ControlRelay(f"R{n}").spare("contact") for n in (1, 2, 3, 4, 5))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(S[20]) as X1: load(R1)
    with power(P, ret=N1):
        with wire(S[21]) as X2: load(R2)
    with power(X1, ret=N1):
        with wire(*S[:20]):
            with wire(Or(X1, X2), Or(S[22], X2)) as Z1: ...
            load(R3)
    with power(Z1, ret=N1): load(R4)
""",
    "a row past the frame that moved the end column of a short row, from a review": """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    S = [LimitSwitch(f"LS{n}").no for n in range(1, 26)]
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(*S[:24]): load(R1)
        with wire(S[24]): load(R2)
""",
    "a row that fits the sheet made too long for a wide wire number, from a review": """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    S = [LimitSwitch(f"LS{n}").no for n in range(1, 18)]
    LS30 = LimitSwitch("LS30")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(*S): load(R1)
        with wire(LS30.no("W1234567890123456789")): load(R2)
""",
    "a row past the frame whose wide wire number put a row that fits out of its group, from a review": """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    S = [LimitSwitch(f"LS{n}").no for n in range(1, 66)]
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(*S[:25], S[64]("W1234567890123456789")): load(R1)
        with wire(*S[25:42]): load(R2)
        with wire(S[42]): load(R3)
""",
    "wire numbers of the lines into one join at two xs, from a review": """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    LS1, LS2, LS3 = LimitSwitch("LS1"), LimitSwitch("LS2"), LimitSwitch("LS3")
    LS4, LS5 = LimitSwitch("LS4"), LimitSwitch("LS5")
    R1 = ControlRelay("R1").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no, Or(LS2.no, And(LS3.no, LS4.no), LS5.no)): load(R1)
""",
    "an Or that fits a page with no room for the motor below it, from Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    MTR1 = Motor("MTR1").pin(Earth, PE)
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
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB9) as T1: ...
    with power(L1, L2, L3):
        load(MTR1)
    with power(L1, L2, L3):
        with wire(Or(Or(CB1, CB2), Or(CB3, And(CB4, CB5)), Or(CB6, And(CB7, CB8), And(T1, CB10)))):
            load(MTR2)
            load(MTR3)
""",
    "a row with no body that does not fit below the rows around it, from Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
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
    CB11 = Breaker("CB11", poles=3)
    CB12 = Breaker("CB12", poles=3)
    CB13 = Breaker("CB13", poles=3)
    CB14 = Breaker("CB14", poles=3)
    CB15 = Breaker("CB15", poles=3)
    CB16 = Breaker("CB16", poles=3)
    CB17 = Breaker("CB17", poles=3)
    MTR1 = Motor("MTR1", "BlowerMotorDrive").pin(Earth, PE)
    LS1 = LimitSwitch("LS1")
    CB18 = Breaker("CB18", poles=3)
    CB19 = Breaker("CB19", poles=3)
    CB20 = Breaker("CB20", poles=3)
    CB21 = Breaker("CB21", poles=3)
    CB22 = Breaker("CB22", poles=3)
    CB23 = Breaker("CB23", poles=3)
    CB24 = Breaker("CB24", poles=3)
    CB25 = Breaker("CB25", poles=3)
    MTR2 = Motor("MTR2", "BlowerMotorDrive").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(3, wires=4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(CB4) as T2: ...
    with power(L1, L2, L3):
        with wire(CB5) as T3: ...
    with power(L1, L2, L3):
        with wire(CB11) as T4: ...
    with power(L1, L2, L3):
        with wire(CB15) as T5: ...
    with power(L1, L2, L3):
        with wire(CB18) as T6: ...
    with power(L1, L2, L3):
        with wire(CB21) as T7: ...
    with power(L1, L2, L3):
        with wire(CB25) as T8: ...
    with power(T1):
        with wire(Or(Or(And(CB2, CB3), T2), And(T3, Or(T1, CB6))), Or(CB7, CB8)):
            with wire(CB9):
                with wire(Or(And(CB10, Or(T4, CB12)), And(CB13, Or(CB14, And(T5, CB16)))), CB17) as Z1: ...
                with wire(Or(TB[1, 2, 3], LS1.no, T6), Or(And(Or(And(CB19, CB20), And(T7, CB22), CB23), Or(CB24, T8)), T8)):
                    load(MTR2)
    with power(Z1): load(MTR1)
""",
    "an arrow down skips the rails under a bracket for the rest of its block on that page, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    CB3 = Breaker("CB3", poles=3)
    CB4 = Breaker("CB4", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
    MTR4 = Motor("MTR4").pin(Earth, PE)
    MTR5 = Motor("MTR5").pin(Earth, PE)
    MTR6 = Motor("MTR6").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(T1) as Z1:
            with wire(Or(Or(CB2, T1, T1), And(T1, CB3))):
                with wire(CB4):
                    load(MTR1)
                    load(MTR2)
                load(MTR3)
            load(MTR4)
        load(MTR6)
    with power(Z1): load(MTR5)
""",
    "a rail chains past a page that draws it only under names, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    MTR1 = Motor("MTR1").pin(Earth, PE)
    LS1 = LimitSwitch("LS1")
    CB = [Breaker(f"CB{n}", poles=3) for n in range(1, 34)]
    CB1, CB2, CB3, CB4, CB5, CB6, CB7, CB8, CB9, CB10, CB11 = CB[:11]
    CB12, CB13, CB14, CB15, CB16, CB17, CB18, CB19, CB20, CB21, CB22 = CB[11:22]
    CB23, CB24, CB25, CB26, CB27, CB28, CB29, CB30, CB31, CB32, CB33 = CB[22:]
    MTR2 = Motor("MTR2", "Rotate").pin(Earth, PE)
    MTR3 = Motor("MTR3", "Rotate").pin(Earth, PE)
    MTR4 = Motor("MTR4", "Rotate").pin(Earth, PE)
    MTR5 = Motor("MTR5").pin(Earth, PE)
    MTR6 = Motor("MTR6", "Rotate").pin(Earth, PE)
    MTR7 = Motor("MTR7").pin(Earth, PE)
    MTR8 = Motor("MTR8", "Rotate").pin(Earth, PE)
    MTR9 = Motor("MTR9").pin(Earth, PE)
    MTR10 = Motor("MTR10").pin(Earth, PE)
    MTR11 = Motor("MTR11").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(3, wires=4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(CB7) as T2: ...
    with power(L1, L2, L3):
        with wire(CB23) as T3: ...
    with power(L1, L2, L3):
        with wire(CB25) as T4: ...
    with power(L1, L2, L3):
        with wire(CB27) as T5: ...
    with power(L1, L2, L3):
        with wire(CB29) as T6: ...
    with power(L1, L2, L3):
        load(MTR1)
        with wire(LS1.no):
            with wire(Or(T1, Or(CB2, CB3, CB4), TB[1, 2, 3]), CB5) as Z1_LATCHED:
                with wire(CB6, Or(And(T2, Or(T2, And(CB8, CB9), And(CB10, CB11))), And(CB12, CB13))):
                    load(MTR2)
                    load(MTR3)
                load(MTR4)
            with wire(Or(CB14, CB15, CB16), CB17, CB18) as Z2_LATCHED:
                with wire(Or(CB19, And(Or(CB20, And(CB21, CB22)), Or(And(T3, CB24), And(T4, CB26))))):
                    load(MTR6)
                load(MTR7)
                load(MTR8)
            with wire(Or(Or(T5, And(T1, CB28)), And(T6, CB30), Or(CB31, And(CB32, CB33)))):
                load(MTR10)
        load(MTR11)
    with power(Z1_LATCHED): load(MTR5)
    with power(Z2_LATCHED): load(MTR9)
""",
    "a down arrow toward a page that sets the rest of its block aside, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    MTR1 = Motor("MTR1", "BlowerMotorDrive").pin(Earth, PE)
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
    CB11 = Breaker("CB11", poles=3)
    CB12 = Breaker("CB12", poles=3)
    CB13 = Breaker("CB13", poles=3)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(CB5) as T2: ...
    with power(L1, L2, L3):
        load(MTR1)
        with wire(Or(And(T1, CB2), Or(CB3, CB4, And(T2, CB6))), Or(CB7, And(Or(And(T2, CB8), CB9, CB10), Or(CB11, CB12))), CB13) as Z1: ...
    with power(L1, L2, L3):
        load(MTR3)
    with power(Z1): load(MTR2)
""",
    "a ret= rail that the head of its block never reaches, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1")
    LS2 = LimitSwitch("LS2")
    CB1 = Breaker("CB1", poles=3)
    MTR1, MTR2 = (Motor(tag).pin(Earth, PE) for tag in ("MTR1", "MTR2"))
    R2 = ControlRelay("R2").spare("contact")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    R3 = ControlRelay("R3").spare("contact")
    LS6 = LimitSwitch("LS6")
    R4 = ControlRelay("R4").spare("contact")
    LS7 = LimitSwitch("LS7")
    LS8 = LimitSwitch("LS8")
    LS9 = LimitSwitch("LS9")
    LS10 = LimitSwitch("LS10")
    R5 = ControlRelay("R5").spare("contact")
    R6 = ControlRelay("R6").spare("contact")
    TB = Strip("TB", T=Terminals(1, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(L1, L2, L3):
        with wire(CB1): load(MTR2)
    with power(P, ret=N1):
        with wire(LS5.no) as X2: load(R3)
    with power(P, ret=N1):
        with wire(LS6.no) as X3: load(R4)
    with power(P, ret=N1):
        with wire(Or(X1, LS2.no)):
            with power(X1, X2, X3): load(MTR1)
        load(R2)
        with wire(LS3.no):
            with wire(Or(And(LS4.no, Or(X2, X3, And(R1.contact, LS7.no))), X2), Or(LS8.no, Or(LS9.no, LS10.no), TB[1])) as Z1: ...
            load(R6)
    with power(Z1, ret=N1): load(R5)
""",
    "a ret= rail that only a nested block reaches before a break, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    R1 = ControlRelay("R1")
    LS5 = LimitSwitch("LS5")
    LS6 = LimitSwitch("LS6")
    LS7 = LimitSwitch("LS7")
    R2 = ControlRelay("R2").spare("contact")
    LS8 = LimitSwitch("LS8")
    R3 = ControlRelay("R3").spare("contact")
    LS9 = LimitSwitch("LS9")
    R4 = ControlRelay("R4").spare("contact")
    LS10 = LimitSwitch("LS10")
    R5 = ControlRelay("R5").spare("contact")
    R6 = ControlRelay("R6").spare("contact")
    MTR1 = Motor("MTR1").pin(Earth, PE)
    LS11 = LimitSwitch("LS11")
    R7 = ControlRelay("R7").spare("contact")
    R8 = ControlRelay("R8").spare("contact")
    LS12 = LimitSwitch("LS12")
    R9 = ControlRelay("R9").spare("contact")
    LS13 = LimitSwitch("LS13")
    R10 = ControlRelay("R10").spare("contact")
    TB = Strip("TB", T=Terminals(2, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS7.no) as X1: load(R2)
    with power(P, ret=N1):
        with wire(LS8.no) as X2: load(R3)
    with power(P, ret=N1):
        with wire(LS9.no) as X3: load(R4)
    with power(P, ret=N1):
        with wire(LS1.no) as Z1_LATCHED:
            with power(Z1_LATCHED, ret=N1):
                with wire(LS2.no, LS3.no, LS4.no):
                    load(R1)
            with wire(LS5.no, Or(LS6.no, X1)):
                with wire(Or(Or(X2, And(X1, R1.contact)), And(X3, LS10.no), X1)) as Z2:
                    load(R5)
                with power(X1, X2, X3): load(MTR1)
                with wire(Or(TB[1], LS11.no), TB[2]):
                    load(R7)
            load(R8)
        with wire(LS12.no) as Z3: ...
        with wire(LS13.no):
            load(R10)
    with power(Z2, ret=N1): load(R6)
    with power(Z3, ret=N1): load(R9)
""",
    "a numbered line from an Or below a break that ends in the air, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1")
    LS2 = LimitSwitch("LS2")
    R2 = ControlRelay("R2")
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    R3 = ControlRelay("R3")
    R4 = ControlRelay("R4").spare("contact")
    R5 = ControlRelay("R5").spare("contact")
    R6 = ControlRelay("R6").spare("contact")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    CB3 = Breaker("CB3", poles=3)
    MTR1 = Motor("MTR1", "BlowerMotorDrive").pin(Earth, PE)
    R7 = ControlRelay("R7").spare("contact")
    R8 = ControlRelay("R8").spare("contact")
    LS6 = LimitSwitch("LS6")
    R9 = ControlRelay("R9").spare("contact")
    LS7 = LimitSwitch("LS7")
    R10 = ControlRelay("R10").spare("contact")
    LS8 = LimitSwitch("LS8")
    LS9 = LimitSwitch("LS9")
    LS10 = LimitSwitch("LS10")
    R11 = ControlRelay("R11").spare("contact")
    LS11 = LimitSwitch("LS11")
    LS12 = LimitSwitch("LS12")
    LS13 = LimitSwitch("LS13")
    R12 = ControlRelay("R12").spare("contact")
    LS14 = LimitSwitch("LS14")
    LS15 = LimitSwitch("LS15")
    LS16 = LimitSwitch("LS16")
    R13 = ControlRelay("R13").spare("contact")
    LS17 = LimitSwitch("LS17")
    LS18 = LimitSwitch("LS18")
    R14 = ControlRelay("R14").spare("contact")
    LS19 = LimitSwitch("LS19")
    LS20 = LimitSwitch("LS20")
    LS21 = LimitSwitch("LS21")
    R15 = ControlRelay("R15").spare("contact")
    R16 = ControlRelay("R16").spare("contact")
    R17 = ControlRelay("R17").spare("contact")
    TB = Strip("TB", T=Terminals(4, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(L1, L2, L3):
        with wire(CB3) as T1: ...
    with power(P, ret=N1):
        with wire(LS6.no) as X2: load(R9)
    with power(P, ret=N1):
        with wire(LS7.no) as X3: load(R10)
    with power(P, ret=N1):
        with wire(LS10.no) as X4: load(R11)
    with power(P, ret=N1):
        with wire(LS13.no) as X5: load(R12)
    with power(P, ret=N1):
        with wire(LS16.no) as X6: load(R13)
    with power(P, ret=N1):
        with wire(LS18.no) as X7: load(R14)
    with power(P, ret=N1):
        with wire(LS21.no) as X8: load(R15)
    with power(X1, ret=N1):
        with wire(LS2.no) as Z1:
            load(R2)
            with wire(R1.contact, CB1, R2.contact) as Z2:
                with wire(CB2) as Z3:
                    load(R3)
        with wire(LS3.no, LS4.no, Or(And(LS5.no, TB[1]), TB[2])):
            with power(T1): load(MTR1)
    with power(X1, ret=N1):
        load(R7)
        load(R8)
        with wire(Or(And(Or(X2, X3), R3.contact), TB[3]), Or(Or(And(X1, LS8.no), LS9.no, X3), X4), TB[4]):
            with wire(LS11.no, Or(LS12.no, Or(And(X5, LS14.no), LS15.no, And(X6, LS17.no)), X7), Or(And(X4, LS19.no), LS20.no, X8)):
                load(R16)
            load(R17)
    with power(Z3, ret=N1): load(R4)
    with power(Z2, ret=N1): load(R5)
    with power(Z1, ret=N1): load(R6)
""",
    "a wire of an Or in an Or that a break draws in two pieces, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    R1 = ControlRelay("R1").spare("contact")
    LS1 = LimitSwitch("LS1")
    R2 = ControlRelay("R2").spare("contact")
    LS2 = LimitSwitch("LS2")
    R3 = ControlRelay("R3").spare("contact")
    LS3 = LimitSwitch("LS3")
    R4 = ControlRelay("R4").spare("contact")
    R5 = ControlRelay("R5").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R2)
    with power(P, ret=N1):
        with wire(LS2.no) as X2: load(R3)
    with power(P, ret=N1):
        with wire(LS3.no) as X3: load(R4)
    with power(P, ret=N1):
        load(R1)
    with power(P, ret=N1):
        with wire(Or(X1, X1)):
            with wire(Or(X1, And(Or(X2, X1, X3), Or(X2, X1)))) as Z1: ...
    with power(Z1, ret=N1): load(R5)
""",
    "a rail chains past a page that starts it only under a bracket, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    CB2 = Breaker("CB2", poles=3)
    CB3 = Breaker("CB3", poles=3)
    CB4 = Breaker("CB4", poles=3)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
    CB5 = Breaker("CB5", poles=3)
    CB6 = Breaker("CB6", poles=3)
    MTR4 = Motor("MTR4").pin(Earth, PE)
    MTR5 = Motor("MTR5").pin(Earth, PE)
    MTR6 = Motor("MTR6").pin(Earth, PE)
    MTR7 = Motor("MTR7").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(3, wires=4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(TB[1, 2, 3]) as Z1:
            with wire(T1):
                load(MTR1)
            with wire(Or(T1, And(CB2, CB3))):
                with wire(CB4) as Z2: ...
                load(MTR3)
                with wire(Or(And(T1, Or(And(T1, CB5), T1, T1)), And(T1, CB6))) as Z3: ...
        load(MTR6)
    with power(L1, L2, L3):
        load(MTR7)
    with power(Z2): load(MTR2)
    with power(Z3): load(MTR4)
    with power(Z1): load(MTR5)
""",
    "a rail that cites the first arrow of a name of three points, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    MTR1 = Motor("MTR1", "Rotate").pin(Earth, PE)
    CB2 = Breaker("CB2", poles=3)
    CB3 = Breaker("CB3", poles=3)
    CB4 = Breaker("CB4", poles=3)
    CB5 = Breaker("CB5", poles=3)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
    MTR4 = Motor("MTR4").pin(Earth, PE)
    CB6 = Breaker("CB6", poles=3)
    MTR5 = Motor("MTR5").pin(Earth, PE)
    MTR6 = Motor("MTR6").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(CB4) as T2: ...
    with power(T1):
        load(MTR1)
    with power(T1):
        with wire(Or(And(CB2, CB3), T1)):
            with wire(Or(T2, And(CB5, Or(T1, T1)), T1)):
                load(MTR2)
                load(MTR3)
                load(MTR4)
            with wire(CB6):
                load(MTR5)
                load(MTR6)
""",
    "a right rail in a row drawn on the rail of its block, which ends at an arrow down below its last tap, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    R1 = ControlRelay("R1")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    LS6 = LimitSwitch("LS6")
    R2 = ControlRelay("R2")
    LS7 = LimitSwitch("LS7")
    R3 = ControlRelay("R3")
    LS8 = LimitSwitch("LS8")
    R4 = ControlRelay("R4")
    LS9 = LimitSwitch("LS9")
    LS10 = LimitSwitch("LS10")
    R5 = ControlRelay("R5")
    R6 = ControlRelay("R6").spare("contact")
    R7 = ControlRelay("R7").spare("contact")
    LS11 = LimitSwitch("LS11")
    R8 = ControlRelay("R8").spare("contact")
    R9 = ControlRelay("R9").spare("contact")
    R10 = ControlRelay("R10").spare("contact")
    R11 = ControlRelay("R11").spare("contact")
    LS12 = LimitSwitch("LS12")
    R12 = ControlRelay("R12").spare("contact")
    R13 = ControlRelay("R13").spare("contact")
    R14 = ControlRelay("R14").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS3.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS6.no) as X2: load(R2)
    with power(P, ret=N1):
        with wire(LS7.no) as X3: load(R3)
    with power(P, ret=N1):
        with wire(LS8.no) as X4: load(R4)
    with power(P, ret=N1):
        with wire(LS10.no) as X5: load(R5)
    with power(P, ret=N1):
        with wire(LS11.no) as X6: load(R8)
    with power(P, ret=N1):
        with wire(LS1.no):
            with wire(Or(Or(LS2.no, And(X1, R1.contact)), Or(X1, And(LS4.no, LS5.no), X2)), Or(X3, Or(And(X1, R2.contact), R3.contact)), Or(X4, And(LS9.no, Or(X5, R4.contact, X1)), X1)) as Z1:
                with power(Z1):
                    load(R6)
                    load(R7)
                with wire(Or(X6, And(R5.contact, Or(X1, X1, X1)))):
                    load(R9)
                    load(R10)
                with power(Z1, ret=N2):
                    load(R11)
            with wire(LS12.no) as Z2: ...
        load(R13)
    with power(P, ret=N1):
        load(R14)
    with power(Z2, ret=N1): load(R12)
""",
    "a row set aside on the 6 pt grid for references that the layout does not print, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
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
    CB11 = Breaker("CB11", poles=3)
    CB12 = Breaker("CB12", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(CB2) as T2: ...
    with power(T1):
        with wire(Or(And(T2, Or(T1, T1)), CB3), Or(CB4, And(CB5, Or(And(T1, CB6), CB7))), Or(Or(CB8, CB9, And(CB10, CB11)), CB12)) as Z1: ...
    with power(T1):
        load(MTR2)
    with power(Z1): load(MTR1)
""",
    "a row set aside on a later page on the 6 pt grid for references that the layout does not print, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
    CB3 = Breaker("CB3", poles=3)
    CB4 = Breaker("CB4", poles=3)
    CB5 = Breaker("CB5", poles=3)
    CB6 = Breaker("CB6", poles=3)
    CB7 = Breaker("CB7", poles=3)
    CB8 = Breaker("CB8", poles=3)
    CB9 = Breaker("CB9", poles=3)
    CB10 = Breaker("CB10", poles=3)
    CB11 = Breaker("CB11", poles=3)
    CB12 = Breaker("CB12", poles=3)
    CB13 = Breaker("CB13", poles=3)
    CB14 = Breaker("CB14", poles=3)
    CB15 = Breaker("CB15", poles=3)
    CB16 = Breaker("CB16", poles=3)
    CB17 = Breaker("CB17", poles=3)
    CB18 = Breaker("CB18", poles=3)
    CB19 = Breaker("CB19", poles=3)
    CB20 = Breaker("CB20", poles=3)
    CB21 = Breaker("CB21", poles=3)
    CB22 = Breaker("CB22", poles=3)
    CB23 = Breaker("CB23", poles=3)
    CB24 = Breaker("CB24", poles=3)
    MTR4 = Motor("MTR4", "Rotate").pin(Earth, PE)
    MTR5 = Motor("MTR5").pin(Earth, PE)
    CB25 = Breaker("CB25", poles=3)
    MTR6 = Motor("MTR6", "BlowerMotorDrive").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(12, wires=4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB3) as T1: ...
    with power(L1, L2, L3):
        with wire(CB8) as T2: ...
    with power(L1, L2, L3):
        with wire(CB13) as T3: ...
    with power(L1, L2, L3):
        with wire(CB14) as T4: ...
    with power(L1, L2, L3):
        with wire(CB15) as T5: ...
    with power(L1, L2, L3):
        with wire(CB22) as T6: ...
    with power(L1, L2, L3):
        with wire(CB24) as T7: ...
    with power(L1, L2, L3):
        with wire(CB25) as T8: ...
    with power(L1, L2, L3):
        with wire(Or(TB[1, 2, 3], Or(CB1, CB2))):
            load(MTR1)
            load(MTR2)
        load(MTR3)
        with wire(TB[4, 5, 6], Or(Or(And(T1, CB4), CB5, T1), And(T1, TB[7, 8, 9]))):
            with wire(TB[10, 11, 12], CB6, Or(And(Or(CB7, And(T2, CB9)), CB10), Or(And(CB11, CB12), T3, T4), And(T5, Or(And(CB16, CB17), And(CB18, CB19), And(CB20, CB21))))):
                with wire(Or(And(T6, CB23), T7)):
                    load(MTR4)
                    load(MTR5)
                with wire(T8):
                    load(MTR6)
""",
    "an Or that starts from a name of three points, which the oracle joined to no arrow of the name, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    CB3 = Breaker("CB3", poles=3)
    CB4 = Breaker("CB4", poles=3)
    CB5 = Breaker("CB5", poles=3)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(Or(T1, CB2)) as Z1: ...
        with wire(Or(CB3, And(T1, CB4), CB5)) as Z2: ...
    with power(L1, L2, L3):
        load(MTR3)
    with power(Z1): load(MTR1)
    with power(Z2): load(MTR2)
""",
    "an Or that lists a name of three points twice": """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    MTR2 = Motor("MTR2").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(Or(T1, T1)) as Z1: ...
    with power(Z1): load(MTR2)
""",
    "a row set aside for room under its last part that it does not print, above the arrows of a page break, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    CB3 = Breaker("CB3", poles=3)
    CB4 = Breaker("CB4", poles=3)
    CB5 = Breaker("CB5", poles=3)
    CB6 = Breaker("CB6", poles=3)
    CB7 = Breaker("CB7", poles=3)
    CB8 = Breaker("CB8", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(Or(Or(And(T1, CB2), CB3, CB4), CB5, Or(CB6, And(T1, CB7), CB8))) as Z1: ...
        load(MTR2)
    with power(L1, L2, L3):
        load(MTR3)
    with power(Z1): load(MTR1)
""",
    "a terminal that a page draws again for a block that starts from the name on it, which the oracle took for a break in the block before, Hypothesis": """\nfrom ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    R4 = ControlRelay("R4").spare("contact")
    R5 = ControlRelay("R5").spare("contact")
    R6 = ControlRelay("R6").spare("contact")
    R7 = ControlRelay("R7").spare("contact")
    R8 = ControlRelay("R8").spare("contact")
    R9 = ControlRelay("R9").spare("contact")
    TB = Strip("TB", T=Terminals(1, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(Or(X1, X1, X1), TB[1]) as Z1:
            load(R2)
            load(R3)
        with wire(R1.contact) as Z2:
            load(R5)
            load(R6)
    with power(P, ret=N1):
        load(R8)
        load(R9)
    with power(Z1, ret=N1): load(R4)
    with power(Z2, ret=N1): load(R7)
""",
    "three terminals that a page draws again for a block that starts from the name on them, Hypothesis": """\nfrom ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
    CB2 = Breaker("CB2", poles=3)
    MTR4 = Motor("MTR4").pin(Earth, PE)
    MTR5 = Motor("MTR5").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(3, wires=4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB2) as T1: ...
    with power(L1, L2, L3):
        with wire(CB1, TB[1, 2, 3]) as Z1: ...
        load(MTR2)
        load(MTR3)
    with power(L1, L2, L3):
        with wire(Or(T1, T1, T1)) as Z2:
            load(MTR4)
    with power(Z1): load(MTR1)
    with power(Z2): load(MTR5)
""",
    "an Or whose branches are all terminals, with its name started again by a later block, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    MTR3 = Motor("MTR3").pin(Earth, PE)
    MTR4 = Motor("MTR4").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(6, wires=4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(Or(TB[1, 2, 3], TB[4, 5, 6])) as Z1:
            load(MTR3)
    with power(Z1): load(MTR4)
""",
    "an Or of three lines with a one-pole branch beside a branch that ends at terminals, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    LS1 = LimitSwitch("LS1")
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(3, wires=4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(Or(And(CB1, TB[1, 2, 3]), LS1.no)):
            load(MTR1)
            load(MTR2)
""",
    "an Or with a branch from a named point through a terminal, over a row that starts at a terminal, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1")
    R2 = ControlRelay("R2").spare("contact")
    TB = Strip("TB", T=Terminals(2, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(Or(And(X1, TB[1]), R1.contact)):
            with wire(TB[2]): load(R2)
""",
    "a name of several points in a header beside terminals in series, which joined the line into TB-1 to a line that shows TB-4, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
EARTH2 = Rail.earth("EARTH2")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(6, wires=4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(T1):
        with wire(Or(And(TB[1, 2, 3], TB[4, 5, 6]), T1)):
            load(MTR1)
""",
    "a block named Z1 in the body of a row of one line beside a three-pole breaker, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    LS1 = LimitSwitch("LS1")
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1):
            with wire(LS1.no) as Z1:
                with power(Z1):
                    load(MTR1)
""",
    "a block named Z1 in the body of a row of one line beside an Or of three-pole branches, Hypothesis": """\
from ferrule import *
from ferrule.hardware.generic import *

P, Q, N1, N2, N3 = Rail.supply("P", "Q", "N1", "N2", "N3")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    LS1 = LimitSwitch("LS1")
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(T1):
        with wire(Or(And(T1, CB2), T1)):
            with wire(LS1.no) as Z1:
                with power(Z1):
                    load(MTR1)
""",
    "two motors on rails of their own beside an Or of three-pole breakers, issue 235": """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    CB3 = Breaker("CB3", poles=3)
    CB4 = Breaker("CB4", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(Or(CB1, CB2, CB3)):
            with wire(CB4):
                with power(L1, L2, L3):
                    load(MTR1)
                    load(MTR2)
                load(MTR3)
""",
    "two motors on rails of their own beside an Or of three-pole names, issue 235": """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    CB3 = Breaker("CB3", poles=3)
    CB4 = Breaker("CB4", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
        with wire(CB2) as T2: ...
        with wire(Or(CB3, T1, T2)):
            with wire(CB4):
                with power(L1, L2, L3):
                    load(MTR1)
                    load(MTR2)
                load(MTR3)
""",
    "an Or of one-line branches beside a motor on rails of its own, issue 235": """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    LS6 = LimitSwitch("LS6")
    MTR1 = Motor("MTR1").pin(Earth, PE)
    R1 = ControlRelay("R1").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(Or(LS1.no, LS2.no, LS3.no, And(LS4.no, LS5.no))):
            with wire(LS6.no):
                with power(L1, L2, L3): load(MTR1)
                load(R1)
""",
    "a one-line branch and a name beside a breaker of three poles, issue 235": """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS2.no) as X1: load(R2)
    with power(P, ret=N1):
        load(R1)
        with wire(CB1):
            with wire(Or(And(R1.contact, LS1.no), X1), CB2) as Z1: ...
    with power(Z1, ret=N1): load(R3)
""",
    "a sensor's 0 V lead that no row draws, to the bank of ret=, issue 275": SENSOR_TO_A_BANK,
}
