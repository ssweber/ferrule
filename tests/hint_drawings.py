"""Drawings with one mistake each, whose hints hold code.

`tests/test_hint_code.py` pastes that code into the drawing. Each drawing is the
code of its finding, a word for the case when a code has several, and the lines
after `HEAD`.
"""

from __future__ import annotations

HEAD = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Contact, Input, Jumper, Load, Pin, Port, Source, Through, Transform
MAIN = Location("Main")
FIELD = Location("Field")
L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N", volts="208y/120vac")
"""

# Outputs 1 and 2 share the screw V1, and output 3 has V2 for itself.
PLC = """\
class PLC(PlcModule):
    logic = Load("24V", Return("0V"), symbol="plc_power", default=True)
    x1 = Input("X1", symbol="plc_input", address="X001")
    y1 = Through("V1", "Y1", symbol="plc_output", address="Y001", symmetric=True)
    y2 = Through("V1", "Y2", symbol="plc_output", address="Y002", symmetric=True)
    y3 = Through("V2", "Y3", symbol="plc_output", address="Y003", symmetric=True)
P, M = Rail.supply("P", neutral="M", volts="24vdc")
"""

DRAWINGS: list[tuple[str, str, str]] = [
    (
        "ends-meet",
        "two switches",
        """\
with MAIN: CR1 = ControlRelay("CR1").spare("contact")
with FIELD: LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")
with Sheet("S"):
    with power(L1, ret=N):
        with wire(LS1.no): load(CR1)
        with wire(LS2.no): load(CR1)
""",
    ),
    (
        "unconnected-pin",
        "earth pin",
        """\
PE = Rail.earth("PE")
with FIELD: MTR1 = Motor("MTR1")
with Sheet("S"):
    with power(L1, L2, L3): load(MTR1)
""",
    ),
    (
        "unconnected-pin",
        "no earth rail",
        """\
with FIELD: MTR1 = Motor("MTR1")
with Sheet("S"):
    with power(L1, L2, L3): load(MTR1)
""",
    ),
    (
        "unconnected-pin",
        "contact",
        """\
with MAIN: CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(CR1["13"]): load(CR1)
""",
    ),
    (
        "device-unused",
        "relay",
        """\
with MAIN: CR1 = ControlRelay("CR1")
""",
    ),
    (
        "spare-earth",
        "motor",
        """\
PE = Rail.earth("PE")
with FIELD: MTR1 = Motor("MTR1").spare("PE")
with Sheet("S"):
    with power(L1, L2, L3): load(MTR1)
""",
    ),
    (
        "no-default",
        "contact and coil",
        """\
with MAIN: M1 = Contactor("M1", aux="NO")
with FIELD: MTR1 = Motor("MTR1").pin(Earth, Rail.earth("PE"))
with Sheet("S"):
    with power(L1, ret=N), wire(M1.aux): load(M1)
    with power(L1, L2, L3): feed(M1)
    with power(M1.poles): load(MTR1)
""",
    ),
    (
        "no-nc",
        "contact",
        """\
with MAIN:
    PB1 = Pushbutton("PB1", contacts="NO")
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N), wire(PB1.nc): load(CR1)
""",
    ),
    (
        "no-no",
        "contact",
        """\
with MAIN:
    PB1 = Pushbutton("PB1", contacts="NC")
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N), wire(PB1): load(CR1)
""",
    ),
    (
        "nc-point",
        "rail",
        """\
with MAIN: CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1.nc, ret=N): load(CR1)
""",
    ),
    (
        "label-point",
        "rail",
        """\
with MAIN: CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1("7"), ret=N): load(CR1)
""",
    ),
    (
        "color-unknown",
        "wire",
        """\
with MAIN: CR1 = ControlRelay("CR1")
with FIELD: LS1 = LimitSwitch("LS1")
with Sheet("S"):
    with power(L1, ret=N), wire(LS1.no("7", color="ORNGE")): load(CR1)
""",
    ),
    (
        "color-unknown",
        "lead",
        """\
with MAIN: CR1 = ControlRelay("CR1")
with FIELD: LS1 = LimitSwitch("LS1", leads={"14": "ORNGE"})
with Sheet("S"):
    with power(L1, ret=N), wire(LS1.no("7")): load(CR1)
""",
    ),
    (
        "circuit-unknown",
        "heater",
        """\
class Heater(Device):
    element = Load("1", Return("2"), symbol="box", default=True, circuit="heating")
with FIELD: HTR1 = Heater("HTR1")
with Sheet("S"):
    with power(L1, ret=N): load(HTR1)
""",
    ),
    (
        "color-unknown",
        "one line of three",
        """\
P1, P2, P3 = Rail.supply("P1", "P2", "P3", volts="480vac", color="BRN,ORNGE,YEL")
PE = Rail.earth("PE")
with FIELD: MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(P1, P2, P3): load(MTR1)
""",
    ),
    (
        "bare-strip",
        "row of three lines",
        """\
PE = Rail.earth("PE")
with MAIN: TB = Strip("TB", T=Terminals(6))
with FIELD: MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3), wire(TB): load(MTR1)
""",
    ),
    (
        "bare-strip",
        "three poles",
        """\
PE = Rail.earth("PE")
with MAIN:
    TB = Strip("TB", T=Terminals(6))
    CB1 = Breaker("CB1", poles=3)
with FIELD: MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3): feed(CB1)
    with power(CB1):
        with wire(TB): load(MTR1)
""",
    ),
    (
        "bare-strip",
        "row of one line",
        """\
with MAIN:
    TB = Strip("TB", T=Terminals(6))
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N), wire(TB): load(CR1)
""",
    ),
    (
        "unknown-part",
        "run with a prefix",
        """\
PE = Rail.earth("PE")
with MAIN: TB = Strip("TB", T=Terminals(["A1", "A2", "A3"]))
with FIELD: MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3), wire(TB["A1..A3"]): load(MTR1)
""",
    ),
    (
        "unknown-part",
        "place",
        """\
with MAIN:
    TB = Strip("TB", T=Terminals(["A1"]))
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N), wire(TB["A2"]): load(CR1)
""",
    ),
    (
        "unknown-pin",
        "tag",
        """\
with MAIN: CR1 = ControlRelay("CR1").pin("CR1:A1", L1).pin("A2", N)
""",
    ),
    (
        "pin-target",
        "terminal",
        """\
with MAIN:
    TB = Strip("TB", T=Terminals(["spare"]))
    CR1 = ControlRelay("CR1").pin("A1", TB.spare).pin("A2", N)
with Sheet("S"):
    with power(L1): feed(TB["spare"])
""",
    ),
    (
        "pin-extra",
        "point",
        """\
with MAIN: CR1 = ControlRelay("CR1").pin({"A1": L1}, N).pin("A2", N)
""",
    ),
    (
        "earth-on-supply",
        "breaker",
        """\
with MAIN: CR1 = ControlRelay("CR1").pin("A2", N)
PE = Rail.earth("PE")
with FIELD: MTR1 = Motor("MTR1").pin(Earth, N)
with Sheet("S"):
    with power(L1): load(CR1)
    with power(L1, L2, L3): load(MTR1)
""",
    ),
    (
        "rail-name",
        "earth with no name",
        """\
PE = Rail.earth()
with FIELD: MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3): load(MTR1)
""",
    ),
    (
        "name-colon",
        "strip",
        """\
with MAIN:
    TB = Strip("TB:1", T=Terminals(2))
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N), wire(TB[1]): load(CR1)
""",
    ),
    (
        "supply-one-line",
        "one line",
        """\
OV = Rail.supply("0V", volts="24vdc")
""",
    ),
    (
        "rail-kind",
        "plain call",
        """\
P24 = Rail("0V")
with MAIN: CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N): load(CR1)
""",
    ),
    (
        "untagged",
        "a required option",
        """\
with MAIN: AUX = AuxBlock(aux="NO")
""",
    ),
    (
        "pin-clash",
        "a required option",
        """\
@dataclass(kw_only=True)
class Block(Device):
    parts_on_host = True
    turns: int
    timed = Contact(no=(Pin("13", label="63"), Pin("14", label="64")))
    plug = Attach(kind="aux-front", plug=True)
with MAIN:
    M1 = Contactor("M1", aux="NO").mount(Block(turns=3)).spare("poles", "aux")
with Sheet("S"):
    with power(L1, ret=N): load(M1)
""",
    ),
    (
        "mount-item",
        "tag",
        """\
with MAIN:
    AUX1 = AuxBlock("AUX1", aux="NO").spare()
    M1 = Contactor("M1").mount("AUX1")
with Sheet("S"):
    with power(L1, ret=N): load(M1)
""",
    ),
    (
        "show-item",
        "not a list",
        """\
with MAIN:
    TB = Strip("TB", T=Terminals(4))
    CR1 = ControlRelay("CR1")
with Sheet("S", show=TB):
    with power(L1, ret=N), wire(TB[1]): load(CR1)
""",
    ),
    (
        "outside-location",
        "relay",
        """\
CR1 = ControlRelay("CR1", "Pump on").pin("A1", L1).pin("A2", N)
""",
    ),
    (
        "not-through",
        "coil in a wire",
        """\
with MAIN:
    PB1 = Pushbutton("PB1", contacts="NO")
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N), wire(PB1, CR1.coil): ...
""",
    ),
    (
        "wrong-verb",
        "coil in a feed",
        """\
with MAIN: CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N): feed(CR1.coil)
""",
    ),
    (
        "wrong-verb",
        "minus of another supply",
        """\
PE = Rail.earth("PE")
with MAIN:
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    PS2 = PowerSupply("PS2", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
M1 = PS1.neg("0V")
with Sheet("S"):
    with power(PS2.neg): feed(M1)
""",
    ),
    (
        "wrong-verb",
        "minus of another supply with a wire number",
        """\
PE = Rail.earth("PE")
with MAIN:
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    PS2 = PowerSupply("PS2", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
M1 = PS1.neg("0V")
with Sheet("S"):
    with power(PS2.neg): feed(M1("7"))
""",
    ),
    (
        "wrong-verb",
        "contact in a load",
        """\
with MAIN:
    PB1 = Pushbutton("PB1", contacts="NO")
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N): load(PB1)
""",
    ),
    (
        "point-in-header",
        "rail",
        """\
with MAIN: CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N), wire(L2): load(CR1)
""",
    ),
    (
        "not-fed",
        "terminal",
        """\
with MAIN:
    TB = Strip("TB", T=Terminals(2))
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(TB[1], ret=N): load(CR1)
""",
    ),
    (
        "guard-not-in-series",
        "overload",
        """\
PE = Rail.earth("PE")
with MAIN:
    OL1 = Overload("OL1")
    M1 = Contactor("M1").mount(OL1)
with FIELD: MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3), wire(M1.poles, OL1): load(MTR1)
    with power(L1, ret=N): load(M1)
""",
    ),
    (
        "guard-not-in-series",
        "two contactors",
        """\
PE = Rail.earth("PE")
with MAIN:
    OL1 = Overload("OL1")
    M1 = Contactor("M1", aux="NC").mount(OL1)
    M2 = Contactor("M2", aux="NC")
with FIELD: MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3), wire(M1.poles): feed(OL1.poles)
    with power(L3, L2, L1), wire(M2.poles): feed(OL1.poles)
    with power(OL1.poles): load(MTR1)
    with power(L1, ret=N):
        with wire(M2.aux.nc, OL1.trip.nc): load(M1)
        with wire(M1.aux.nc): load(M2)
""",
    ),
    (
        "line-count",
        "too few terminals",
        """\
PE = Rail.earth("PE")
with MAIN: TB = Strip("TB", T=Terminals(6))
with FIELD: MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3), wire((TB[1], TB[2])): load(MTR1)
""",
    ),
    (
        "row-outside-sheet",
        "row",
        """\
with MAIN: CR1 = ControlRelay("CR1")
with power(L1, ret=N): load(CR1)
""",
    ),
    (
        "endpoint-outside-row",
        "load",
        """\
with MAIN: CR1 = ControlRelay("CR1").pin("A1", L1).pin("A2", N)
with Sheet("S"): load(CR1)
""",
    ),
    (
        "unused-point",
        "point",
        """\
with MAIN:
    PB1 = Pushbutton("PB1", contacts="NO")
    CR1 = ControlRelay("CR1").pin("A1", L1).pin("A2", N)
with Sheet("S"):
    with power(L1), wire(PB1) as ON: ...
""",
    ),
    (
        "part-type",
        "load",
        """\
from ferrule.parts import Load
with MAIN: CR1 = ControlRelay("CR1").pin("A1", L1).pin("A2", N)
with Sheet("S"):
    with power(L1): Load(CR1)
""",
    ),
    (
        "label-args",
        "two numbers",
        """\
PE = Rail.earth("PE")
with MAIN: CB1 = Breaker("CB1", poles=3)
with FIELD: MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3), wire(CB1("1", "2", "3")): load(MTR1)
""",
    ),
    (
        "rating-value",
        "volts",
        """\
(P,) = Rail.supply("P", volts=24)
""",
    ),
    (
        "strip-item",
        "a keyword of another spelling",
        """\
with MAIN:
    TB = Strip("TB", part=KN_T12, colour="red", T=Terminals(2))
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N), wire(TB[1]): load(CR1)
""",
    ),
    (
        "pin-what",
        "terminal",
        """\
with MAIN:
    TB = Strip("TB", T=Terminals(2)).spare(1)
    TB.spare(TB[2])
""",
    ),
    (
        "bare-family",
        "a timed contact and an instant one",
        """\
with MAIN:
    TR1 = TimerRelay("TR1", off_delay="30 s", contacts="SPDT")
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N), wire(TR1): load(CR1)
""",
    ),
    (
        "bare-family",
        "a timed contact and a contact of the part class",
        """\
class Dial(TimerRelay):
    part = "K1"
    quick = Contact(no=("31", "34"))
with MAIN:
    TR1 = Dial("TR1", off_delay="30 s").spare("coil")
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N), wire(TR1): load(CR1)
""",
    ),
    (
        "line-count",
        "a contactor with a timer block",
        """\
with MAIN:
    M1 = Contactor("M1", aux="NO").mount(TimerBlock(on_delay="5 s")).spare("coil")
    CR1 = ControlRelay("CR1")
with FIELD: MTR1 = Motor("MTR1").pin(Earth, Rail.earth("PE"))
with Sheet("S"):
    with power(L1, L2, L3), wire(M1): load(MTR1)
    with power(L1, ret=N), wire(M1): load(CR1)
""",
    ),
    (
        "no-nc",
        "a contactor with a timer block",
        """\
with MAIN:
    M1 = Contactor("M1", aux="NO").mount(TimerBlock(on_delay="5 s")).spare("coil")
    CR1 = ControlRelay("CR1")
with FIELD: MTR1 = Motor("MTR1").pin(Earth, Rail.earth("PE"))
with Sheet("S"):
    with power(L1, L2, L3), wire(M1): load(MTR1)
    with power(L1, ret=N), wire(M1.nc): load(CR1)
""",
    ),
    (
        "unknown-part",
        "the instant contact of a timer",
        """\
with MAIN:
    TR1 = TimerRelay("TR1", off_delay="30 s", timed="NO").spare("coil")
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N), wire(TR1.contact): load(CR1)
""",
    ),
    (
        "bare-family",
        "two closed contacts",
        """\
with MAIN:
    ES1 = EStop("ES1", contacts="NC NC")
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N), wire(ES1.nc): load(CR1)
""",
    ),
    (
        "contacts-unused",
        "contactor",
        """\
with MAIN: M1 = Contactor("M1", aux="NO")
with Sheet("S"):
    with power(L1, ret=N): load(M1)
""",
    ),
    (
        "volts-missing",
        "three rails",
        """\
P, M, N1 = Rail.supply("P", "M", "N1", volts="24vdc")
with FIELD: H1 = Horn("H1", volts="24vdc")
with Sheet("S"):
    with power(P, ret=N1): load(H1)
""",
    ),
    (
        "no-earth-rail",
        "panel",
        """\
with MAIN: HMI1 = HMI("HMI1").pin(Earth, L1).spare("power")
""",
    ),
    (
        "bad-item",
        "screw",
        """\
with MAIN:
    CR1 = ControlRelay("CR1")
    CR2 = ControlRelay("CR2").spare("contact")
with Sheet("S"):
    with power(L1, ret=N): load(CR1)
    with power(L1, ret=N), wire(CR1["13"]): load(CR2)
""",
    ),
    (
        "bad-item",
        "screw of a lamp",
        """\
with MAIN:
    PB1 = Pushbutton("PB1", contacts="NO")
    PL1 = PilotLight("PL1")
with Sheet("S"):
    with power(L1, ret=N), wire(PB1): feed(PL1["X1"])
""",
    ),
    (
        "bad-item",
        "screw of a coil",
        """\
with MAIN:
    PB1 = Pushbutton("PB1", contacts="NO")
    CR1 = ControlRelay("CR1").spare("contact")
with Sheet("S"):
    with power(L1, ret=N), wire(PB1): feed(CR1["A2"])
""",
    ),
    (
        "bad-item",
        "screw of a power supply",
        """\
with MAIN:
    PB1 = Pushbutton("PB1", contacts="NO")
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").spare("+", "-").pin(
        Earth, Rail.earth("PE")
    )
with Sheet("S"):
    with power(L1, ret=N), wire(PB1): feed(PS1["L"])
""",
    ),
    (
        "bad-item",
        "screw of an input",
        PLC
        + """\
with MAIN:
    PB1 = Pushbutton("PB1", contacts="NO")
    plc = PLC("PLC1").spare("24V", "0V", "V1", "Y1", "Y2", "V2", "Y3")
with Sheet("S"):
    with power(P, ret=M), wire(PB1): feed(plc["X1"])
""",
    ),
    (
        "bad-item",
        "supply screw of a PLC",
        PLC
        + """\
with MAIN:
    PB1 = Pushbutton("PB1", contacts="NO")
    plc = PLC("PLC1").spare("X1", "V1", "Y1", "Y2", "V2", "Y3")
with Sheet("S"):
    with power(P, ret=M), wire(PB1): feed(plc["24V"])
""",
    ),
    (
        "bad-item",
        "screw of an output",
        PLC
        + """\
with MAIN:
    PB1 = Pushbutton("PB1", contacts="NO")
    TB1 = Strip("TB1", Z=Bank(4))
    plc = PLC("PLC1").spare("24V", "0V", "X1", "V1", "Y1", "Y2")
with Sheet("S"):
    with power(P, ret=M), wire(PB1): load(plc["V2"])
    with power(plc.y3): feed(TB1.Z)
""",
    ),
    (
        "bad-item",
        "common of a PLC",
        PLC
        + """\
with MAIN:
    PB1 = Pushbutton("PB1", contacts="NO")
    plc = PLC("PLC1").spare("24V", "0V", "X1", "Y1", "Y2", "V2", "Y3")
with Sheet("S"):
    with power(P, ret=M), wire(PB1): feed(plc["V1"])
""",
    ),
    (
        "bad-item",
        "screw that a pin connects to a terminal",
        """\
with MAIN:
    PB1 = Pushbutton("PB1", contacts="NO")
    TB1 = Strip("TB1", Z=Bank(4))
    CR1 = ControlRelay("CR1").pin("13", TB1.Z)
    CR2 = ControlRelay("CR2").spare("contact")
with Sheet("S"):
    with power(L1, ret=N): load(CR1)
    with power(TB1.Z, ret=N), wire(CR1.contact): load(CR2)
    with power(L1), wire(PB1): feed(CR1["13"])
""",
    ),
    (
        "not-source",
        "coil",
        """\
with MAIN: CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(CR1.coil): load(CR1)
""",
    ),
    (
        "cable-shield",
        "not a location",
        """\
C1 = Cable("C1", cores=2, ends=(MAIN, FIELD), shield="Main").spare(1, 2)
""",
    ),
    (
        "not-started",
        "terminal",
        """\
with MAIN: TB = Strip("TB", T=Terminals(2))
with Sheet("S"):
    with power(L1): feed(TB[1])
""",
    ),
    (
        "not-tapped",
        "terminal in a block",
        """\
with MAIN:
    TB = Strip("TB", T=Terminals(2))
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L2): feed(TB[1])
    with power(L1, ret=N):
        with power(TB[1]): load(CR1)
""",
    ),
    (
        "contact-twice",
        "aux contact that a block can add",
        """\
with MAIN:
    M1 = Contactor("M1", aux="NO")
    M1.spare("poles")
    CR1 = ControlRelay("CR1")
    CR2 = ControlRelay("CR2")
with Sheet("S"):
    with power(L1, ret=N):
        load(M1)
        with wire(M1.aux): load(CR1)
        with wire(M1.aux): load(CR2)
""",
    ),
    (
        "contact-twice",
        "aux contact beside an unused one",
        """\
with MAIN:
    M1 = Contactor("M1", aux="NO NO")
    M1.spare("poles")
    CR1 = ControlRelay("CR1")
    CR2 = ControlRelay("CR2")
with Sheet("S"):
    with power(L1, ret=N):
        load(M1)
        with wire(M1.aux[1]): load(CR1)
        with wire(M1.aux[1]): load(CR2)
""",
    ),
    (
        "contact-twice",
        "contact in two rows",
        """\
with MAIN:
    LS1 = LimitSwitch("LS1")
    CR1 = ControlRelay("CR1")
    CR2 = ControlRelay("CR2")
with Sheet("S"):
    with power(L1, ret=N):
        with wire(LS1.no): load(CR1)
        with wire(LS1.no): load(CR2)
""",
    ),
    (
        "chained",
        "five coils",
        """\
with MAIN:
    LS1 = LimitSwitch("LS1")
    CR1 = ControlRelay("CR1")
    CR2 = ControlRelay("CR2")
    CR3 = ControlRelay("CR3")
    CR4 = ControlRelay("CR4")
    CR5 = ControlRelay("CR5")
with Sheet("S"):
    with power(L1, ret=N), wire(LS1.no):
        for relay in (CR1, CR2, CR3, CR4, CR5): load(relay)
""",
    ),
    (
        "chained",
        "two contactors and a motor",
        """\
PE = Rail.earth("PE")
with MAIN:
    F = Contactor("F").spare("coil")
    R = Contactor("R").spare("coil")
with FIELD: MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3), wire(F.poles): load(MTR1)
    with power(L3, L2, L1), wire(R.poles): load(MTR1)
""",
    ),
    (
        "chained",
        "a start circuit",
        """\
with MAIN:
    TB = Strip("TB", A=Bank(6))
    CR1 = ControlRelay("CR1")
with FIELD:
    PB1 = Pushbutton("PB1", contacts="NO")
    PB2 = Pushbutton("PB2", contacts="NO")
with Sheet("S"):
    with power(L1, ret=N), wire(Or(PB1, PB2, CR1.contact), TB.A): load(CR1)
""",
    ),
    (
        "unknown-part",
        "the open side of a contact",
        """\
with MAIN:
    CR1 = ControlRelay("CR1")
    CR2 = ControlRelay("CR2")
with Sheet("S"):
    with power(L1, ret=N), wire(CR1.contact.no): load(CR2)
    with power(L1, ret=N): load(CR1)
""",
    ),
    (
        "contact-side",
        "a contact with two sides, and no side named",
        """\
with MAIN:
    CR1 = ControlRelay("CR1", contacts="DPDT")
    CR2 = ControlRelay("CR2")
with Sheet("S"):
    with power(L1, ret=N), wire(CR1.contact[1]("5")): load(CR2)
    with power(L1, ret=N): load(CR1)
""",
    ),
    (
        "side-spelling",
        "a tilde on a contact",
        """\
with MAIN:
    CR1 = ControlRelay("CR1", contacts="NC")
    CR2 = ControlRelay("CR2")
with Sheet("S"):
    with power(L1, ret=N), wire(~CR1.contact): load(CR2)
    with power(L1, ret=N): load(CR1)
""",
    ),
    (
        "side-spelling",
        "the wire number before .nc",
        """\
with MAIN:
    CR1 = ControlRelay("CR1", contacts="NC")
    CR2 = ControlRelay("CR2")
with Sheet("S"):
    with power(L1, ret=N), wire(CR1("5").nc): load(CR2)
    with power(L1, ret=N): load(CR1)
""",
    ),
    (
        "no-truth",
        "not before a contact",
        """\
with MAIN:
    CR1 = ControlRelay("CR1", contacts="NC")
    CR2 = ControlRelay("CR2")
with Sheet("S"):
    with power(L1, ret=N), wire(not CR1.contact): load(CR2)
    with power(L1, ret=N): load(CR1)
""",
    ),
    (
        "no-default",
        "the coil of a contactor in a feed",
        """\
with MAIN: C1 = Contactor("C1")
with FIELD: MTR1 = Motor("MTR1").pin(Earth, Rail.earth("PE"))
with Sheet("S"):
    with power(L1, L2, L3), wire(C1): load(MTR1)
    with power(L1, ret=N): feed(C1)
""",
    ),
    (
        "or-jumpered",
        "two switches and a bank",
        """\
with MAIN:
    TB = Strip("TB", A=Bank(6))
    CR1 = ControlRelay("CR1").spare("contact")
with FIELD:
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
with Sheet("S"):
    with power(L1, ret=N), wire(Or(LS1.no, LS2.no), TB.A): load(CR1)
""",
    ),
    (
        "screw-full",
        "return",
        """\
with MAIN:
    CR1 = ControlRelay("CR1").pin(Return, N)
    CR2 = ControlRelay("CR2")
    CR3 = ControlRelay("CR3")
with Sheet("S"):
    with power(L1): load(CR1)
    with power(L1, ret=CR1["A2"]):
        load(CR2)
        load(CR3)
""",
    ),
    (
        "terminal-full",
        "bank",
        """\
with MAIN:
    TB = Strip("TB", A=Bank(4))
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N), wire(Or(And(TB[2], LS1.no), And(TB[2], LS2.no))): load(CR1)
""",
    ),
    (
        "mount-misfit",
        "socket",
        """\
with MAIN:
    CR1 = ControlRelay("CR1", contacts="NC").mount(RelaySocket()).spare("contact")
with Sheet("S"):
    with power(L1, ret=N): load(CR1)
""",
    ),
    (
        "wire-outside-power",
        "limit switch",
        """\
with MAIN:
    LS1 = LimitSwitch("LS1")
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with wire(LS1.no): load(CR1)
""",
    ),
    (
        "not-a-block",
        "wire",
        """\
with MAIN:
    LS1 = LimitSwitch("LS1")
    CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N):
        wire(LS1.no); load(CR1)
""",
    ),
    (
        "power-as",
        "rail",
        """\
with MAIN: CR1 = ControlRelay("CR1")
with Sheet("S"):
    with power(L1, ret=N) as FEED: load(CR1)
""",
    ),
    (
        "symmetric-fed",
        "contact",
        """\
with MAIN:
    K1 = RS4N_DE("K1").pin("13", L2).pin(Return, N)
    CR1 = ControlRelay("CR1").spare("contact")
with Sheet("S"):
    with power(L1, ret=N), wire(K1.ch[1]): load(CR1)
""",
    ),
    (
        "pin-two-points",
        "ret=",
        """\
with MAIN: CR1 = ControlRelay("CR1").pin(Return, L2).spare("contact")
with Sheet("S"):
    with power(L1, ret=N): load(CR1)
""",
    ),
    (
        "pin-two-points",
        "row",
        """\
with MAIN: CR1 = ControlRelay("CR1").pin("A1", L2).spare("contact")
with Sheet("S"):
    with power(L1, ret=N): load(CR1)
""",
    ),
    (
        "linked-apart",
        "ret=",
        """\
with MAIN: K1 = RS4N_DE("K1").pin("1..4", L2, jumpered=True).spare("ch[1..4]")
with Sheet("S"):
    with power(L1, ret=L2):
        load(K1.coil[1])
        load(K1.coil[3])
        load(K1.coil[4])
    with power(L1, ret=N): load(K1.coil[2])
""",
    ),
    (
        "ret-two-points",
        "source",
        """\
class Supplied(Device):
    coil = Load("A1", Return("A2"), default=True)
    out = Source("V")
    link = Jumper("A2", "V")
with MAIN: K1 = Supplied("K1")
with Sheet("S"):
    with power(L1, ret=N): load(K1)
""",
    ),
    (
        "side-spelling",
        "a side on a contact of a selector switch",
        """\
with MAIN:
    CR1 = ControlRelay("CR1").spare("contact")
    SS1 = Selector("SS1", positions="HAND OFF AUTO", contacts="HAND AUTO")
with Sheet("S"):
    with power(L1, ret=N):
        with wire(SS1.hand.nc): load(CR1)
""",
    ),
    (
        "unknown-part",
        "selector's word",
        """\
with MAIN:
    CR1 = ControlRelay("CR1").spare("contact")
    SS1 = Selector("SS1", positions="HAND OFF AUTO", contacts="HAND AUTO")
with Sheet("S"):
    with power(L1, ret=N):
        with wire(SS1.manual): load(CR1)
""",
    ),
    (
        "bare-family",
        "selector",
        """\
with MAIN:
    CR1 = ControlRelay("CR1").spare("contact")
    SS1 = Selector("SS1", positions="HAND OFF AUTO", contacts="HAND HAND")
with Sheet("S"):
    with power(L1, ret=N):
        with wire(SS1.hand): load(CR1)
""",
    ),
    (
        "one-channel",
        "an unused contact",
        """\
with MAIN: SR1 = SafetyRelay("SR1").spare("supply", "S34", "S52", "out1", "out2", "out3", "aux")
with FIELD:
    ES1 = EStop("ES1", contacts="NC NC")
with Sheet("S"):
    with power(SR1.s11), wire(ES1.contact[1].nc): sense(SR1.s12)
    with power(SR1.s21): sense(SR1.s22)
""",
    ),
    (
        "one-channel",
        "a spare contact",
        """\
with MAIN: SR1 = SafetyRelay("SR1").spare("supply", "S34", "S52", "out1", "out2", "out3", "aux")
with FIELD:
    ES1 = EStop("ES1", contacts="NC NC").spare("contact[2]")
with Sheet("S"):
    with power(SR1.s11), wire(ES1.contact[1].nc): sense(SR1.s12)
    with power(SR1.s21): sense(SR1.s22)
""",
    ),
    (
        "one-channel",
        "both contacts in one channel",
        """\
with MAIN: SR1 = SafetyRelay("SR1").spare("supply", "S34", "S52", "out1", "out2", "out3", "aux")
with FIELD:
    ES1 = EStop("ES1", contacts="NC NC")
with Sheet("S"):
    with power(SR1.s11), wire(ES1.contact[1].nc, ES1.contact[2].nc): sense(SR1.s12)
    with power(SR1.s21): sense(SR1.s22)
""",
    ),
    (
        "one-channel",
        "the only contact",
        """\
with MAIN: SR1 = SafetyRelay("SR1").spare("supply", "S34", "S52", "out1", "out2", "out3", "aux")
with FIELD:
    ES1 = EStop("ES1")
with Sheet("S"):
    with power(SR1.s11), wire(ES1.nc): sense(SR1.s12)
    with power(SR1.s21): sense(SR1.s22)
""",
    ),
    (
        "wrong-test-output",
        "an unused output",
        """\
with MAIN: SR1 = SafetyRelay("SR1").spare("supply", "S34", "S52", "out1", "out2", "out3", "aux")
with FIELD:
    ES1 = EStop("ES1", contacts="NC NC")
with Sheet("S"):
    with power(SR1.s11):
        with wire(ES1.contact[1].nc): sense(SR1.s12)
        with wire(ES1.contact[2].nc): sense(SR1.s22)
""",
    ),
    (
        "wrong-test-output",
        "a spare output",
        """\
with MAIN: SR1 = SafetyRelay("SR1").spare("supply", "S34", "S52", "out1", "out2", "out3", "aux", "S21")
with FIELD:
    ES1 = EStop("ES1", contacts="NC NC")
with Sheet("S"):
    with power(SR1.s11):
        with wire(ES1.contact[1].nc): sense(SR1.s12)
        with wire(ES1.contact[2].nc): sense(SR1.s22)
""",
    ),
    (
        "contacts-unused",
        "relay of a module",
        """\
with MAIN:
    module = RS4N_DE("R5-8", relays="R5..R8").spare("coil[2..4]", "ch[2..4]")
    pump, R6, R7, R8 = module.relays
with Sheet("S"):
    with power(L1, ret=N): load(pump)
""",
    ),
    (
        "wrong-verb",
        "contact of a relay of a module",
        """\
with MAIN:
    module = RS4N_DE("R5-8", relays="R5..R8").spare("coil[2..4]", "ch[2..4]")
    pump, R6, R7, R8 = module.relays
with Sheet("S"):
    with power(L1, ret=N):
        load(pump)
        load(pump.ch)
""",
    ),
    (
        "unknown-part",
        "relay of a module",
        """\
with MAIN:
    P1, N1 = Rail.supply("P1", neutral="N1", volts="24vdc")
    PL1 = PilotLight("PL1")
    module = RS4N_DE("R5-8", relays="R5..R8").spare("coil[2..4]", "ch[2..4]")
    pump, R6, R7, R8 = module.relays
with Sheet("S"):
    with power(P1, ret=N1):
        load(pump)
        with wire(pump.contact): load(PL1)
""",
    ),
    (
        "show-item",
        "relay of a module",
        """\
with MAIN:
    P1, N1 = Rail.supply("P1", neutral="N1", volts="24vdc")
    module = RS4N_DE("R5-8", relays="R5..R8").spare("coil[2..4]", "ch[1..4]")
    pump, R6, R7, R8 = module.relays
with Sheet("S", show=[pump]):
    with power(P1, ret=N1): load(pump)
""",
    ),
    (
        "no-default",
        "relay of a module",
        """\
with MAIN:
    module = RS4N_DE("R5-8", relays="R5..R8").spare("coil[2..4]", "ch[2..4]")
    pump, R6, R7, R8 = module.relays
with Sheet("S"):
    with power(L1, ret=N): load(pump)
    with power(L1): feed(pump)
""",
    ),
    (
        "option-value",
        "too few names for the relays of a module",
        """\
with MAIN:
    P1, N1 = Rail.supply("P1", neutral="N1", volts="24vdc")
    module = RS4N_DE("R5-8", relays="R5..R8").spare("coil[2..4]", "ch[1..4]")
    R5, R6, R7 = module.relays
with Sheet("S"):
    with power(P1, ret=N1): load(module.coil[1])
""",
    ),
    (
        "option-value",
        "names of relays with tags",
        """\
with MAIN:
    P1, N1 = Rail.supply("P1", neutral="N1", volts="24vdc")
    pump = RB105_DE("K1")
    module = RelayModule("K1-2", relays="K1").mount(socket1=pump)
    module.spare("2", "3", "4", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15", "16")
with Sheet("S", show=[module]):
    with power(P1, ret=N1): load(pump)
""",
    ),
    (
        "option-value",
        "names set after the declaration",
        """\
with MAIN:
    P1, N1 = Rail.supply("P1", neutral="N1", volts="24vdc")
    module = RS4N_DE("R5-8").spare("coil[2..4]", "ch[1..4]")
    module.relays = "R5..R8"
    pump, R6, R7, R8 = module.relays
with Sheet("S"):
    with power(P1, ret=N1): load(pump)
""",
    ),
    (
        "option-value",
        "names of a module's relays",
        """\
with MAIN: module = RS4N_DE("R5-8", relays="R5..R7").spare()
""",
    ),
    (
        "option-value",
        "module that names no relays",
        """\
with MAIN:
    P1, N1 = Rail.supply("P1", neutral="N1", volts="24vdc")
    module = RS4N_DE("R5-8").spare("coil[2..4]", "ch[1..4]")
    pump, R6, R7, R8 = module.relays
with Sheet("S"):
    with power(P1, ret=N1): load(pump)
""",
    ),
]
"""The code of each drawing's finding, which case it is, and the lines after `HEAD`."""
