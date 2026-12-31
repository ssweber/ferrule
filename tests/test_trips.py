"""The warning about each contactor that still feeds a motor through an overload that has tripped."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_text
from test_circuit import model_of
from test_field_box import line_of
from test_resolve import reverse, shuffle

import ferrule
from ferrule.built import BuiltProject
from ferrule.checks.trips import Trips
from ferrule.engine import OFF, ON
from ferrule.findings import Finding
from ferrule.movers import throw_of
from ferrule.parts import Through

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Group, Input, Load, Pin, Through

class TwoTrips(Overload):
    moves = {"poles": ("trip", "trip2")}
    trip = Contact(nc=("95", "96"), guards="top:coil")
    trip2 = Contact(nc=("97", "98"))

class Grouped(PlcModule):
    logic = Load("24V", Return("0V"), default=True)
    x1 = Input("X1")
    y1 = Through("V1", "Y1", symmetric=True)
    y2 = Through("V1", "Y2", symmetric=True)
    inputs = Group("x1", common="0V")
    outputs = Group("y1", "y2", common="V1")

class Bare(PlcModule):
    logic = Load("24V", Return("0V"), default=True)
    x1 = Input("X1")
    y1 = Through("V1", "Y1", symmetric=True)
    y2 = Through("V1", "Y2", symmetric=True)

class SixLead(Device):
    windings = Load("U1", "V1", "W1", "U2", "V2", "W2", symbol="motor")

class Vfd(Drive):
    west = "R/L1 S/L2 T/L3 PE RUN RA RC"
    run = Input("RUN")
    ok = Contact(no=("RA", "RC"))

class GroupedVfd(Vfd):
    west = "R/L1 S/L2 T/L3 PE RUN COM RA RC"
    common = Pin("COM", spare=True)
    inputs = Group("run", common="COM")

class StartTimer(TimerRelay):
    start = Input("B1")

class TwoCoils(Device):
    contactor = True
    moves = {"fwd": ("fp",), "rev": ("rp",)}
    fwd = Load("A1", Return("A2"), symbol="coil")
    rev = Load("B1", Return("B2"), symbol="coil")
    fp = Through(("1", "2"), ("3", "4"), ("5", "6"), symbol="power_contact")
    rp = Through(("11", "12"), ("13", "14"), ("15", "16"), symbol="power_contact")

L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
X, N = Rail.supply("X", neutral="N", volts="24vdc")
PE = Rail.earth("PE")
with Location("Panel"):
    CB1 = Breaker("CB1", poles=3)
    PB1, PB2 = Pushbutton("PB1", contacts="NO"), Pushbutton("PB2", contacts="NO")
"""
OL1 = 'OL1 = Overload("OL1")\n'
PAIR = 'MU = Contactor("MU", aux="NO NC"){}\nMD = Contactor("MD", aux="NO NC")\n'
M1 = 'M1 = Motor("M1").pin(Earth, PE)\n'
STARTER = OL1 + PAIR.format(".mount(OL1)") + M1
LINES = "with power(L1, L2, L3), wire(CB1) as (A, B, C): ...\n"
REVERSING = (
    LINES
    + "with power(A, B, C), wire(MU): feed(OL1.poles)\n"
    + "with power(C, B, A), wire(MD): feed(OL1.poles)\n"
    + "with power(OL1.poles): load(M1)\n"
)
CR1 = 'CR1 = ControlRelay("CR1", contacts="NO NO")\n'
CR2 = CR1.replace("CR1", "CR2")
PLC = 'PLC1 = Grouped("PLC1").pin("24V", X).pin("0V", N).pin("V1", X)\n'
SAFETY = 'SR1 = SafetyRelay("SR1")\nPB3 = Pushbutton("PB3", contacts="NO")\n'
CHANNELS = (
    "with power(SR1.s11):\n"
    "    sense(SR1.s52)\n"
    "    with wire(OL1.trip.nc):\n"
    "        sense(SR1.s12)\n"
    "        with wire(PB3): sense(SR1.reset)\n"
    "with power(SR1.s21): sense(SR1.s22)\n"
    "with power(X, ret=N): load(SR1)\n"
)


# Types that a shop could write. `drawing()` puts the ones in the file that *devices* names.
SHOP = {
    "GroupedStarter": """\
class GroupedStarter(SoftStarter):
    west = "1L1 3L2 5L3 ST A1 COM"
    common = Pin("COM", spare=True)
    inputs = Group("start", common="COM")
""",
    "Hmi": """\
@dataclass(kw_only=True)
class Hmi(Selector):
    cpu: Device | None = Host()
    logic = Load("24V", Return("0V"), default=True)
    x1 = Input("X1")
""",
    "Meter": """\
class Meter(Device):
    poles = Through(("1", "2"), ("3", "4"), ("5", "6"), default=True)
    di = Input("DI")
""",
    "Reader": """\
class Reader(Overload):
    terminals = (*Overload.terminals, "DI")
    di = Input("DI")
""",
    "Powered": """\
class Powered(Overload):
    terminals = (*Overload.terminals, "A1", "A2", "DI")
    logic = Load("A1", Return("A2"))
    di = Input("DI")
""",
    "Controller": """\
class Controller(Device):
    logic = Load("24V", Return("0V"))
    x1 = Input("X1")
    out1 = Contact(no=("1", "2"))
    out2 = Contact(no=("3", "4"))
""",
    "Redundant": """\
class Redundant(Device):
    a, b = Transform("A+", Return("A-")), Transform("B+", Return("B-"))
    pos, neg = Source("+"), Source("-", minus=True)
""",
    "Station": """\
class Station(Selector):
    ready = Input("RDY")
""",
    "Ups": """\
class Ups(Device):
    input = Transform("I+", Return("I-"), default=True)
    pos, neg = Source("+"), Source("-", minus=True)
""",
    "Wound": """\
class Wound(Motor):
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor_3ph", circuit="power")
""",
    "Halves": """\
class Halves(Motor):
    windings = Load("T1", "T2", "T3", "T7", "T8", "T9", symbol="motor_3ph", circuit="power")
""",
    "Banks": """\
class Banks(PlcModule):
    logic = Load("24V", Return("0V"), default=True)
    bank1, bank2 = Load("P1", Return("M1")), Load("P2", Return("M2"))
    y1 = Through("V1", "Y1", symmetric=True)
""",
    "TwoRelays": """\
class TwoRelays(Device):
    in1, in2 = Load("1+", Return("1-")), Load("2+", Return("2-"))
    out1 = Contact(no=("11", "12"), solid_state=True)
    out2 = Contact(no=("21", "22"), solid_state=True)
""",
    "Converters": """\
class Converters(Device):
    a, b = Load("1", Return("2")), Load("3", Return("4"))
    out1, out2 = Source("5"), Source("7")
""",
    "Backed": """\
class Backed(Drive):
    west = "R/L1 S/L2 T/L3 PE P24 M24"
    east = "U/T1 V/T2 W/T3 RA RC"
    backup = Load("P24", Return("M24"))
    ok = Contact(no=("RA", "RC"))
""",
    "Healthy": """\
class Healthy(Overload):
    terminals = Overload.terminals[:-2]
    trip = Contact(no=("95", "96"), guards="top:coil")
""",
}


def drawing(devices: str, power: str, control: str) -> str:
    """Return a file with *devices* in the panel, and the rows of the sheets Power and Control."""

    def indented(text: str) -> str:
        return "".join(f"    {line}\n" for line in text.splitlines())

    sheets = f'with Sheet("Power"):\n{indented(power)}with Sheet("Control"):\n{indented(control)}'
    unused = "".join(f"{pb}.spare()\n" for pb in ("PB1", "PB2") if pb not in control)
    types = "".join(
        f"\n{code}"
        for name, code in SHOP.items()
        if f"= {name}(" in devices or f", {name}(" in devices
    )
    if types:
        types = f"from dataclasses import dataclass\nfrom ferrule.parts import Host, Source, Transform\n{types}\n"
    head = HEAD.replace("L1, L2, L3 = Rail", f"{types}L1, L2, L3 = Rail", 1)
    return head + indented(devices + unused) + sheets


def rungs(*rows: str) -> str:
    """Return a block from X to N with *rows*."""
    return "with power(X, ret=N):\n" + "".join(f"    {row}\n" for row in rows)


def build(tmp_path: Path, text: str) -> BuiltProject:
    built = build_text(tmp_path, text, "panel.py")[1]
    assert [f.message for f in built.errors] == []
    return built


def warned(built: BuiltProject) -> list[Finding]:
    return [f for f in built.findings if f.code == "guard-not-in-series"]


VFD = 'VFD1 = Vfd("VFD1").pin(Earth, PE)\n'
DRIVE = VFD + M1.replace("M1", "M2")
DRIVE_ROWS = "with power(A, B, C): load(VFD1)\nwith power(VFD1.output): load(M2)\n"
# KB bypasses the soft starter or the drive, and both feed the motor through OL1.
BYPASSED = 'KB = Contactor("KB")\n' + OL1 + M1
SOFT_ROWS = (
    LINES
    + "with power(A, B, C), wire(SS1): feed(OL1.poles)\n"
    + "with power(A, B, C), wire(KB): feed(OL1.poles)\n"
    + "with power(OL1.poles): load(M1)\n"
)
UP = "with wire(PB1, MD.aux.nc, OL1.trip.nc): load(MU)"
DOWN = "with wire(PB2, MU.aux.nc): load(MD)"
ONE_RUNG = drawing(STARTER, REVERSING, rungs(UP, DOWN))


def test_a_trip_in_the_rung_of_one_contactor_leaves_the_other_one_on(tmp_path: Path) -> None:
    (finding,) = warned(build(tmp_path, ONE_RUNG))
    assert finding.level == "warning"
    assert finding.message == (
        "OL1.trip.nc is not in series with MD.coil. A trip of OL1 would not stop MD."
    )
    assert finding.hint == (
        "move OL1.trip.nc to a place that MD.coil and MU.coil share: ahead of their rows, "
        "or in their common return"
    )
    assert [frame.where.line for frame in finding.frames] == [
        line_of(ONE_RUNG, UP),
        line_of(ONE_RUNG, DOWN),
    ]


NO_TRIP = (UP.replace(", OL1.trip.nc", ""), DOWN)
OUTPUTS = (
    "with wire(PLC1.y1, MD.aux.nc): load(MU)",
    "with wire(PLC1.y2, MU.aux.nc): load(MD)",
)
NO_AUX = [row.replace(", MD.aux.nc", "") for row in OUTPUTS]
FAN = (
    'KF, CB2 = Contactor("KF", aux="NO NC"), Breaker("CB2", poles=3)\n'
    + 'M2 = Motor("M2", speed_switch="NO").pin(Earth, PE)\n'
)
FAN_ROW = "with power(L1, L2, L3), wire(CB2, KF): load(M2)\n"
SMALL_FAN = 'M2 = Motor("M2", phases=1, speed_switch="NO").pin(Earth, PE)\n'
MONITOR = 'PM1 = MonitoringRelay("PM1")\n'
MONITOR_ROW = "with power(L1, L2, L3): load(PM1)\n"
CR1_BOTH = CR1.replace("NO NO", "NO NC")
SINGLE = BYPASSED.replace("KB", "KM")
SINGLE_ROWS = LINES + "with power(A, B, C), wire(KM, OL1): load(M1)\n"
# The trip contact has a wire, and it stops nothing.
LAMP = 'PL1 = PilotLight("PL1")\n'
LAMP_ROW = "with wire(OL1.trip.nc): load(PL1)"
TIMER = 'TR1 = TimerRelay("TR1", on_delay="5 s", timed="NO")\n'
# Another supply of 24 V. Only a fuse joins the two minuses.
SECOND = 'P, M = Rail.supply("P", neutral="M", volts="24vdc")\n'
JOINED = SECOND + 'FU1 = Fuse("FU1").pin("1", M).pin("2", N)\n'
# What a PLC input reads while the trip changes nothing there, or nothing but a contactor.
READS_NO_TRIP = {
    "a relay that is always on": (CR1_BOTH, "", ["load(CR1)", "with wire(CR1): sense(PLC1.x1)"]),
    "a phase monitor": (MONITOR, MONITOR_ROW, ["with wire(PM1.contact.no): sense(PLC1.x1)"]),
    "the fault side of a phase monitor": (
        MONITOR,
        MONITOR_ROW,
        ["with wire(PM1.contact.nc): sense(PLC1.x1)"],
    ),
    "a timer that starts with the supply": (
        TIMER,
        "",
        ["load(TR1)", "with wire(TR1.timed): sense(PLC1.x1)"],
    ),
    "the speed switch of a motor that always runs": (
        FAN.replace("KF, CB2", "CB2").replace('Contactor("KF", aux="NO NC"), ', ""),
        FAN_ROW.replace(", KF", ""),
        ["with wire(M2.speed): sense(PLC1.x1)"],
    ),
    "a relay that is always on, and a button": (
        CR1_BOTH + 'PB3 = Pushbutton("PB3", contacts="NO")\n',
        "",
        ["load(CR1)", "with wire(CR1, PB3): sense(PLC1.x1)"],
    ),
    "the speed switch of a motor that the trip stops": (
        FAN,
        FAN_ROW,
        ["with wire(OL1.trip.nc): load(KF)", "with wire(M2.speed): sense(PLC1.x1)"],
    ),
    "the speed switch of a small motor on a relay that the trip drops": (
        SMALL_FAN + CR1_BOTH,
        "",
        [
            "with wire(OL1.trip.nc): load(CR1)",
            "with wire(CR1): load(M2)",
            "with wire(M2.speed): sense(PLC1.x1)",
        ],
    ),
    "the speed switch of a small motor behind the trip contact": (
        SMALL_FAN,
        "",
        ["with wire(OL1.trip.nc): load(M2)", "with wire(M2.speed): sense(PLC1.x1)"],
    ),
    "a relay behind a contactor that the trip stops": (
        FAN + CR1_BOTH,
        FAN_ROW,
        [
            "with wire(OL1.trip.nc): load(KF)",
            "with wire(KF.aux[1]): load(CR1)",
            "with wire(CR1): sense(PLC1.x1)",
        ],
    ),
    # MD keeps CR1 on while MU runs.
    "a relay that the trip drops only while a contactor is on": (
        CR1_BOTH,
        "",
        [
            "with wire(Or(OL1.trip.nc, MD.aux.nc)): load(CR1)",
            "with wire(CR1.nc): sense(PLC1.x1)",
        ],
    ),
}
# Each drawing leaves the contactors in the list on when OL1 trips.
FAULTS = {
    **{
        f"a PLC that reads {name}": (
            STARTER + PLC + devices,
            REVERSING + power,
            rungs(*rows, *(OUTPUTS if "MD.aux" not in str(rows) else NO_AUX)),
            ["MD", "MU"],
        )
        for name, (devices, power, rows) in READS_NO_TRIP.items()
    },
    "a drive that reads a relay that is always on": (
        SINGLE + LAMP + DRIVE + CR1_BOTH,
        SINGLE_ROWS + DRIVE_ROWS,
        rungs(
            LAMP_ROW, "load(CR1)", "with wire(CR1): sense(VFD1.run)", "with wire(VFD1.ok): load(KM)"
        ),
        ["KM"],
    ),
    # The trip drops KF or CR1, and then the drive gets its run command.
    **{
        f"a drive that the trip starts through {name}": (
            SINGLE + DRIVE.replace("M2", "M3") + devices,
            SINGLE_ROWS + DRIVE_ROWS.replace("M2", "M3") + power,
            rungs(*rows, "with wire(VFD1.ok): load(KM)"),
            ["KM"],
        )
        for name, devices, power, rows in (
            (
                "a contactor",
                FAN,
                FAN_ROW,
                ["with wire(OL1.trip.nc): load(KF)", "with wire(KF.aux[2].nc): sense(VFD1.run)"],
            ),
            (
                "a relay",
                CR1_BOTH,
                "",
                ["with wire(OL1.trip.nc): load(CR1)", "with wire(CR1.nc): sense(VFD1.run)"],
            ),
        )
    },
    # A phase monitor drops its contact at a phase fault, and its supply stays on.
    "the fault side of a phase monitor": (
        STARTER + MONITOR,
        REVERSING + MONITOR_ROW,
        rungs(UP, "with wire(PM1.contact.nc, MU.aux.nc): load(MD)"),
        ["MD"],
    ),
    # P feeds the coil past the trip contact, and the current returns through FU1.
    "a coil with a second feed from another supply": (
        SINGLE + JOINED + 'TB = Strip("TB", S=Terminals(4, wires=5))\n',
        SINGLE_ROWS,
        "with power(X), wire(PB1, OL1.trip.nc): feed(TB[1])\n"
        "with power(P), wire(PB2): feed(TB[1])\n"
        "with power(TB[1], ret=N): load(KM)\n",
        ["KM"],
    ),
    "a soft starter that another supply starts": (
        BYPASSED + LAMP + JOINED + 'SS1 = GroupedStarter("SS1").pin("COM", N)\n',
        SOFT_ROWS,
        "with power(P), wire(PB1): sense(SS1.start)\n"
        + rungs("load(SS1)", LAMP_ROW, "with wire(SS1.run): load(KB)"),
        ["KB"],
    ),
    "the trip in no rung": (
        STARTER.replace('Overload("OL1")', 'Overload("OL1").spare("trip")'),
        REVERSING,
        rungs(UP.replace(", OL1.trip.nc", ""), DOWN),
        ["MD", "MU"],
    ),
    "the overload on no contactor": (
        OL1 + PAIR.format("") + M1,
        REVERSING,
        rungs(UP, DOWN),
        ["MD"],
    ),
    "an aux contact past the trip": (
        STARTER,
        REVERSING,
        rungs(
            "with wire(Or(And(PB1, OL1.trip.nc), MU.aux), MD.aux.nc): load(MU)",
            DOWN,
        ),
        ["MD", "MU"],
    ),
    "a relay in one rung only": (
        STARTER + CR1.replace("NO NO", "NO"),
        REVERSING,
        rungs(
            "with wire(OL1.trip.nc): load(CR1)",
            "with wire(PB1, CR1, MD.aux.nc): load(MU)",
            DOWN,
        ),
        ["MD"],
    ),
    "a pair after the overload": (
        OL1 + PAIR.format("") + M1,
        LINES
        + "with power(A, B, C), wire(OL1) as (D, E, F): ...\n"
        + "with power(D, E, F), wire(MU): load(M1)\n"
        + "with power(F, E, D), wire(MD): load(M1)\n",
        rungs(UP, DOWN),
        ["MD"],
    ),
    "a PLC that reads another contact, and not the trip": (
        STARTER + PLC,
        REVERSING,
        rungs(
            "with wire(PLC1.y1, MD.aux.nc, OL1.trip.nc): load(MU)",
            "with wire(PLC1.y2, MU.aux.nc): load(MD)",
            "with wire(MU.aux): sense(PLC1.x1)",
        ),
        ["MD"],
    ),
    "a PLC that reads the trip and does not drive the coil": (
        STARTER + PLC.replace("\n", '.spare("Y2")\n'),
        REVERSING,
        rungs(
            "with wire(OL1.trip.nc): sense(PLC1.x1)",
            "with wire(PLC1.y1, MD.aux.nc): load(MU)",
            DOWN,
        ),
        ["MD"],
    ),
    "a drive that reads the trip, beside a PLC that does not": (
        STARTER
        + PLC
        + DRIVE.replace("Vfd(", "GroupedVfd(")
        + "VFD1.spare('RA', 'RC')\nPLC1.spare('X1')\n",
        REVERSING + DRIVE_ROWS,
        rungs(
            "with wire(OL1.trip.nc): sense(VFD1.run)",
            "with wire(PLC1.y1, MD.aux.nc): load(MU)",
            "with wire(PLC1.y2, MU.aux.nc): load(MD)",
        ),
        ["MD", "MU"],
    ),
    "two relays of a safety relay that reads their NC contacts": (
        STARTER
        + SAFETY
        + 'PB4 = Pushbutton("PB4", contacts="NC")\n'
        + CR1.replace("NO NO", "NO NC")
        + CR2.replace("NO NO", "NO NC"),
        REVERSING,
        CHANNELS.replace("OL1.trip.nc", "PB4.nc").replace("wire(PB3)", "wire(PB3, CR1.nc, CR2.nc)")
        + rungs(
            "with wire(SR1.out1, OL1.trip.nc): load(CR1)",
            "with wire(SR1.out2): load(CR2)",
            "with wire(PB1, CR1, MD.aux.nc): load(MU)",
            "with wire(PB2, CR2, MU.aux.nc): load(MD)",
        ),
        ["MD"],
    ),
    "a relay that the trip does not turn on, at a PLC input": (
        STARTER + PLC + CR1.replace("NO NO", "NO NC") + CR2.replace("NO NO", "NO"),
        REVERSING,
        rungs(
            "with wire(PLC1.y1, OL1.trip.nc): load(CR1)",
            "with wire(CR1, MD.aux.nc): load(MU)",
            "with wire(PB2, CR1.nc): load(CR2)",
            "with wire(CR2): sense(PLC1.x1)",
            "with wire(PLC1.y2, MU.aux.nc): load(MD)",
        ),
        ["MD"],
    ),
    "the reset of a safety relay": (
        STARTER + SAFETY + 'PB4 = Pushbutton("PB4", contacts="NC")\n',
        REVERSING,
        CHANNELS.replace("OL1.trip.nc", "PB4.nc").replace("wire(PB3)", "wire(PB3, OL1.trip.nc)")
        + rungs(
            "with wire(PB1, SR1.out1, MD.aux.nc): load(MU)",
            "with wire(PB2, SR1.out2, MU.aux.nc): load(MD)",
        ),
        ["MD", "MU"],
    ),
    "a PLC that reads the aux contact of the contactor that the trip stops": (
        STARTER + PLC,
        REVERSING,
        rungs(
            "with wire(PLC1.y1, OL1.trip.nc): load(MU)",
            "with wire(PLC1.y2): load(MD)",
            "with wire(MU.aux.nc): sense(PLC1.x1)",
        ),
        ["MD"],
    ),
    # The input of the meter loses power, and its poles still pass current.
    "a power meter that reads the trip": (
        STARTER + 'PM1 = Meter("PM1")\n',
        REVERSING.replace("wire(CB1)", "wire(CB1, PM1)"),
        rungs(
            "with wire(OL1.trip.nc):",
            "    sense(PM1.di)",
            "    with wire(PB1, MD.aux.nc): load(MU)",
            DOWN,
        ),
        ["MD"],
    ),
    # The trip feeds the supply of the timer and its start input, so the timer turns on.
    "a timer that the trip starts": (
        STARTER + 'TR1 = StartTimer("TR1", off_delay="1 s", timed="NO")\n',
        REVERSING,
        rungs(
            UP,
            "with wire(OL1.trip.no):",
            "    load(TR1)",
            "    sense(TR1.start)",
            "with wire(PB2, TR1.timed, MU.aux.nc): load(MD)",
        ),
        ["MD"],
    ),
    "a PLC that has power only after the trip": (
        STARTER + PLC.replace('.pin("24V", X)', ""),
        REVERSING,
        rungs("with wire(OL1.trip.no):", "    load(PLC1)", "    sense(PLC1.x1)", *OUTPUTS),
        ["MD", "MU"],
    ),
    # The trip closes the start input of the timer, so the timer turns on.
    "a timer whose supply is always on, and that the trip starts": (
        STARTER + 'TR1 = StartTimer("TR1", off_delay="1 s", timed="NO")\n',
        REVERSING,
        rungs(
            UP,
            "load(TR1)",
            "with wire(OL1.trip.no): sense(TR1.start)",
            "with wire(PB2, TR1.timed, MU.aux.nc): load(MD)",
        ),
        ["MD"],
    ),
    "a safety relay whose channel the trip closes": (
        STARTER + SAFETY,
        REVERSING,
        CHANNELS.replace("trip.nc", "trip.no")
        + rungs(
            "with wire(SR1.out1, PB1, MD.aux.nc): load(MU)",
            "with wire(SR1.out2, PB2, MU.aux.nc): load(MD)",
        ),
        ["MD", "MU"],
    ),
    # CR1 has to turn on to stop the contactors. With a blown fuse or a loose wire it doesn't, and
    # nobody notices until the motor trips. So the trip contact belongs in their rungs.
    "the NC contact of a relay that the trip turns on": (
        STARTER + CR1.replace("NO NO", "NC"),
        REVERSING,
        rungs("with wire(OL1.trip.no): load(CR1)", "with wire(CR1.nc):")
        + "".join(f"        {row}\n" for row in NO_TRIP),
        ["MD", "MU"],
    ),
    "the NC contact of a relay that the trip turns on, behind a fuse": (
        STARTER + CR1.replace("NO NO", "NC") + 'FU1 = Fuse("FU1")\n',
        REVERSING,
        rungs("with wire(FU1, OL1.trip.no): load(CR1)", "with wire(CR1.nc):")
        + "".join(f"        {row}\n" for row in NO_TRIP),
        ["MD", "MU"],
    ),
    "the NC contact of a timer that the trip starts": (
        STARTER + 'TR1 = TimerRelay("TR1", on_delay="5 s", timed="NC")\n',
        REVERSING,
        rungs("with wire(OL1.trip.no): load(TR1)", "with wire(TR1.nc):")
        + "".join(f"        {row}\n" for row in NO_TRIP),
        ["MD", "MU"],
    ),
    # MD can come on when CR1 has lost its power.
    "the NC contact of a relay that is always on": (
        STARTER + CR1_BOTH,
        REVERSING,
        rungs(UP, "load(CR1)", "with wire(PB2, CR1.nc, MU.aux.nc): load(MD)"),
        ["MD"],
    ),
    # The trip turns CR1 on only while somebody presses PB3.
    "a relay that needs the trip and a button": (
        STARTER + CR1.replace("NO NO", "NC") + 'PB3 = Pushbutton("PB3", contacts="NO")\n',
        REVERSING,
        rungs("with wire(PB3, OL1.trip.no): load(CR1)", "with wire(CR1.nc):")
        + "".join(f"        {row}\n" for row in NO_TRIP),
        ["MD", "MU"],
    ),
    # CR1 drops with MU, and then MU can start again.
    "a relay that needs the trip and the contactor that it stops": (
        STARTER + CR1.replace("NO NO", "NC"),
        REVERSING,
        rungs("with wire(MU.aux, OL1.trip.no): load(CR1)", "with wire(CR1.nc):")
        + "".join(f"        {row}\n" for row in NO_TRIP),
        ["MD", "MU"],
    ),
}


@pytest.mark.parametrize("case", FAULTS)
def test_the_warning_names_each_contactor_that_stays_on(tmp_path: Path, case: str) -> None:
    devices, power, control, left = FAULTS[case]
    text = drawing(devices, power, control)
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    messages = []
    for project in (
        ferrule.record(path),
        reverse(ferrule.record(path)),
        *(shuffle(ferrule.record(path), seed) for seed in range(3)),
    ):
        built = ferrule.build(project, lock=tmp_path / "none" / "ferrule.lock")
        assert [f.message for f in built.errors] == []
        (finding,) = warned(built)
        messages.append(finding.message)
    # The order of the rows and the sheets changes nothing.
    assert set(messages) == {messages[0]}
    coils = " or ".join(f"{tag}.coil" for tag in left)
    assert messages[0] == (
        f"OL1.trip.nc is not in series with {coils}. A trip of OL1 would not stop {' or '.join(left)}."
    )


BOTH = rungs(
    "with wire(OL1.trip.nc):",
    "    with wire(Or(PB1, MU.aux), MD.aux.nc): load(MU)",
    "    with wire(Or(PB2, MD.aux), MU.aux.nc): load(MD)",
)
# No contactor feeds the motor through OL1 once it has tripped.
RIGHT = {
    "a PLC that gets its supply through a relay that is always on": (
        STARTER + PLC.replace('.pin("24V", X)', "") + CR1_BOTH,
        REVERSING,
        rungs(
            "load(CR1)",
            "with wire(CR1): load(PLC1)",
            "with wire(OL1.trip.nc): sense(PLC1.x1)",
            *OUTPUTS,
        ),
    ),
    "a PLC that gets its supply past an e-stop": (
        STARTER + PLC.replace('.pin("24V", X)', "") + 'ES1 = EStop("ES1", contacts="NC")\n',
        REVERSING,
        rungs(
            "with wire(ES1.nc): load(PLC1)",
            "with wire(OL1.trip.nc): sense(PLC1.x1)",
            *OUTPUTS,
        ),
    ),
    "a PLC input that reads the trip from another supply": (
        STARTER + PLC + SECOND,
        REVERSING,
        "with power(P), wire(OL1.trip.nc): sense(PLC1.x1)\n" + rungs(*OUTPUTS),
    ),
    "a relay that needs a button too, with its NC contact at a PLC input": (
        STARTER + PLC + CR1_BOTH,
        REVERSING,
        rungs(
            "with wire(PB1, OL1.trip.nc): load(CR1)",
            "with wire(CR1.nc): sense(PLC1.x1)",
            *OUTPUTS,
        ),
    ),
    "the NC contact of a relay that needs the trip and an e-stop, at a PLC input": (
        STARTER + PLC + CR1_BOTH + 'ES1 = EStop("ES1", contacts="NC")\n',
        REVERSING,
        rungs(
            "with wire(ES1.nc, OL1.trip.no): load(CR1)",
            "with wire(CR1.nc): sense(PLC1.x1)",
            *OUTPUTS,
        ),
    ),
    "one trip contact of several faults behind an e-stop, at a PLC input": (
        STARTER + PLC + 'ES1 = EStop("ES1", contacts="NC")\nTS1 = LimitSwitch("TS1")\n',
        REVERSING,
        rungs("with wire(ES1.nc, Or(TS1.no, OL1.trip.no)): sense(PLC1.x1)", *OUTPUTS),
    ),
    "ahead of both rungs": (STARTER, REVERSING, BOTH),
    "a trip contact in each rung": (
        STARTER.replace("Overload(", "TwoTrips("),
        REVERSING,
        rungs(UP, DOWN.replace("): load", ", OL1.trip2.nc): load")),
    ),
    "in the return of both coils": (
        STARTER,
        REVERSING,
        "with power(N), wire(OL1.trip.nc) as BACK: ...\n"
        + rungs(*NO_TRIP).replace("ret=N", "ret=BACK"),
    ),
    "a master relay": (
        STARTER + CR1,
        REVERSING,
        rungs(
            "with wire(OL1.trip.nc): load(CR1)",
            "with wire(PB1, CR1.contact[1], MD.aux.nc): load(MU)",
            "with wire(PB2, CR1.contact[2], MU.aux.nc): load(MD)",
        ),
    ),
    "a relay that drops a master relay": (
        STARTER + CR1 + CR2.replace("NO NO", "NO"),
        REVERSING,
        rungs(
            "with wire(OL1.trip.nc): load(CR2)",
            "with wire(CR2): load(CR1)",
            "with wire(PB1, CR1.contact[1], MD.aux.nc): load(MU)",
            "with wire(PB2, CR1.contact[2], MU.aux.nc): load(MD)",
        ),
    ),
    "a safety relay": (
        STARTER + SAFETY,
        REVERSING,
        CHANNELS
        + rungs(
            "with wire(SR1.out1, PB1, MD.aux.nc): load(MU)",
            "with wire(SR1.out2, PB2, MU.aux.nc): load(MD)",
        ),
    ),
    "a main contactor ahead of the pair": (
        STARTER + 'MM = Contactor("MM")\n',
        REVERSING.replace("wire(CB1)", "wire(CB1, MM)"),
        rungs("with wire(OL1.trip.nc): load(MM)", *NO_TRIP),
    ),
    "a main contactor behind the overload": (
        STARTER + 'MM = Contactor("MM")\n',
        REVERSING.replace("power(OL1.poles):", "power(OL1.poles), wire(MM):"),
        rungs("with wire(OL1.trip.nc): load(MM)", *NO_TRIP),
    ),
    "a PLC input": (
        STARTER + PLC,
        REVERSING,
        rungs("with wire(OL1.trip.nc): sense(PLC1.x1)", *OUTPUTS),
    ),
    "a PLC that states no groups": (
        STARTER + PLC.replace("Grouped", "Bare"),
        REVERSING,
        rungs("with wire(OL1.trip.nc): sense(PLC1.x1)", *OUTPUTS),
    ),
    "an NO trip contact at a PLC input": (
        STARTER + PLC,
        REVERSING,
        rungs("with wire(OL1.trip.no): sense(PLC1.x1)", *OUTPUTS),
    ),
    "a relay between the trip and a PLC input": (
        STARTER + PLC + CR1.replace("NO NO", "NO"),
        REVERSING,
        rungs(
            "with wire(OL1.trip.nc): load(CR1)",
            "with wire(CR1): sense(PLC1.x1)",
            *OUTPUTS,
        ),
    ),
    "the NC contact of a relay at a PLC input": (
        STARTER + PLC + CR1.replace("NO NO", "NC"),
        REVERSING,
        rungs(
            "with wire(OL1.trip.nc): load(CR1)",
            "with wire(CR1.nc): sense(PLC1.x1)",
            *OUTPUTS,
        ),
    ),
    "two relays with an interlock, and one of them at a PLC input": (
        STARTER + PLC + CR1.replace("NO NO", "NO NO NC") + CR2.replace("NO NO", "NO NC"),
        REVERSING,
        rungs(
            "with wire(PLC1.y1, CR2.nc, OL1.trip.nc): load(CR1)",
            "with wire(PLC1.y2, CR1.nc): load(CR2)",
            "with wire(CR1.contact[1], MD.aux.nc): load(MU)",
            "with wire(CR2, MU.aux.nc): load(MD)",
            "with wire(CR1.contact[2]): sense(PLC1.x1)",
        ),
    ),
    "a relay that the trip turns on, at a PLC input": (
        STARTER + PLC + CR1.replace("NO NO", "NO"),
        REVERSING,
        rungs(
            "with wire(OL1.trip.no): load(CR1)",
            "with wire(CR1): sense(PLC1.x1)",
            *OUTPUTS,
        ),
    ),
    # CR1 needs the e-stop too. The build still assumes that the program learns of the trip.
    "a relay that needs the trip and an e-stop, at a PLC input": (
        STARTER + PLC + CR1.replace("NO NO", "NO") + 'ES1 = EStop("ES1", contacts="NC")\n',
        REVERSING,
        rungs(
            "with wire(ES1.nc, OL1.trip.no): load(CR1)",
            "with wire(CR1): sense(PLC1.x1)",
            *OUTPUTS,
        ),
    ),
    # The program turns its outputs off when the input reads CR1, and CR1 needs one of them.
    "a relay that needs the trip and an output of the PLC that reads it": (
        STARTER + PLC.replace("\n", '.spare("Y2")\n') + CR1.replace("NO NO", "NO NO NO"),
        REVERSING,
        rungs(
            "with wire(PLC1.y1, OL1.trip.no): load(CR1)",
            "with wire(CR1.contact[1]): sense(PLC1.x1)",
            "with wire(CR1.contact[2], MD.aux.nc): load(MU)",
            "with wire(CR1.contact[3], MU.aux.nc): load(MD)",
        ),
    ),
    "the supply of a PLC with no wired input": (
        STARTER + PLC.replace('.pin("24V", X)', "").replace("\n", '.spare("X1")\n'),
        REVERSING,
        rungs("with wire(OL1.trip.nc): load(PLC1)", *OUTPUTS),
    ),
    "the power supply that feeds the coils": (
        STARTER
        + 'PS1 = PowerSupply("PS1", volts_in="24vdc", volts_out="24vdc").pin(Earth, PE)\n'
        + 'P, M = PS1.pos("P"), PS1.neg("M")\n',
        REVERSING,
        "with power(X, ret=N), wire(OL1.trip.nc): load(PS1)\n"
        + rungs(*NO_TRIP).replace("X, ret=N", "P, ret=M"),
    ),
    "the supply of a controller with an input": (
        STARTER + 'UC1 = Controller("UC1")\n',
        REVERSING,
        rungs(
            "with wire(OL1.trip.nc): load(UC1.logic)",
            "sense(UC1.x1)",
            "with wire(UC1.out1, MD.aux.nc): load(MU)",
            "with wire(UC1.out2, MU.aux.nc): load(MD)",
        ),
    ),
    # CR1 needs the trip and CR2, and the trip stops CR2.
    "a relay that the trip feeds through a relay that it stops": (
        STARTER + CR1.replace("NO NO", "NO") + CR2.replace("NO NO", "NO"),
        REVERSING,
        rungs(
            "with wire(OL1.trip.nc):",
            "    load(CR2)",
            "    with wire(PB1, MD.aux.nc): load(MU)",
            "with wire(OL1.trip.no, CR2): load(CR1)",
            "with wire(PB2, CR1, MU.aux.nc): load(MD)",
        ),
    ),
    # The trip stops the fan M2 too, and MD needs its speed switch.
    "the speed switch of a motor that the trip stops": (
        STARTER
        + 'KF, CB2 = Contactor("KF"), Breaker("CB2", poles=3)\n'
        + 'M2 = Motor("M2", speed_switch="NO").pin(Earth, PE)\n',
        REVERSING + "with power(L1, L2, L3), wire(CB2, KF): load(M2)\n",
        rungs(
            "with wire(OL1.trip.nc):",
            "    load(KF)",
            "    with wire(PB1, MD.aux.nc): load(MU)",
            "with wire(PB2, M2.speed, MU.aux.nc): load(MD)",
        ),
    ),
    "the start input of a soft starter with a bypass": (
        BYPASSED + 'SS1 = SoftStarter("SS1")\n',
        SOFT_ROWS,
        rungs(
            "load(SS1)",
            "with wire(PB1, OL1.trip.nc): sense(SS1.start)",
            "with wire(SS1.run): load(KB)",
        ),
    ),
    "the run input of a drive with a relay": (
        BYPASSED.replace("KB", "KM") + DRIVE,
        LINES + DRIVE_ROWS + "with power(A, B, C), wire(KM, OL1): load(M1)\n",
        rungs(
            "with wire(OL1.trip.nc): sense(VFD1.run)",
            "with wire(VFD1.ok): load(KM)",
        ),
    ),
    # KD drops, and its aux contact takes the run command from the drive.
    "a contactor that stops a drive with a relay": (
        BYPASSED + 'KD = Contactor("KD", aux="NO")\n' + DRIVE,
        SOFT_ROWS.replace("SS1", "KD") + DRIVE_ROWS,
        rungs(
            "with wire(PB1, OL1.trip.nc): load(KD)",
            "with wire(KD.aux): sense(VFD1.run)",
            "with wire(VFD1.ok): load(KB)",
        ),
    ),
    "an NO trip contact at an input of a drive": (
        BYPASSED.replace("KB", "KM") + DRIVE,
        LINES + DRIVE_ROWS + "with power(A, B, C), wire(KM, OL1): load(M1)\n",
        rungs(
            "with wire(OL1.trip.no): sense(VFD1.run)",
            "with wire(VFD1.ok): load(KM)",
        ),
    ),
    "the start input of a timer": (
        STARTER + 'TR1 = StartTimer("TR1", off_delay="1 s", timed="NO NO")\n',
        REVERSING,
        rungs(
            "load(TR1)",
            "with wire(OL1.trip.nc): sense(TR1.start)",
            "with wire(PB1, TR1.timed[1], MD.aux.nc): load(MU)",
            "with wire(PB2, TR1.timed[2], MU.aux.nc): load(MD)",
        ),
    ),
    "an overload with an input that its own trip feeds": (
        STARTER.replace("Overload(", "Reader("),
        REVERSING,
        BOTH + rungs("with wire(OL1.trip.no): sense(OL1.di)"),
    ),
    "an overload with a supply that its own trip feeds": (
        STARTER.replace("Overload(", "Powered("),
        REVERSING,
        BOTH + rungs("sense(OL1.di)", "with wire(OL1.trip.no): load(OL1.logic)"),
    ),
    "an overload with an NO contact that a trip opens": (
        STARTER.replace("Overload(", "Healthy("),
        REVERSING,
        BOTH.replace("trip.nc", "trip"),
    ),
    "a contactor with a spare coil": (
        STARTER.replace('aux="NO NC")\nM1', 'aux="NO NC").spare("coil")\nM1'),
        REVERSING,
        rungs(UP),
    ),
    # The lever is a module of the PLC, and its input reads the trip.
    **{
        f"a lever of a PLC module with the positions {order}": (
            STARTER
            + f'HM1 = Hmi("HM1", positions="{order}", contacts="HAND AUTO")\n'
            + 'HM1.pin("24V", X).pin("0V", N)\n',
            REVERSING,
            rungs(
                "with wire(OL1.trip.nc): sense(HM1.x1)",
                "with wire(HM1.hand[1], MD.aux.nc): load(MU)",
                "with wire(HM1.auto[1], MU.aux.nc): load(MD)",
            ),
        )
        for order in ("HAND AUTO", "AUTO HAND")
    },
    # The trip stops the module, so CR1 and CR2 drop and stay off.
    "two relays with an interlock behind a lever of a PLC module": (
        STARTER
        + CR1.replace("NO NO", "NO NC")
        + CR2.replace("NO NO", "NO NC")
        + 'HM1 = Hmi("HM1", positions="HAND AUTO", contacts="HAND").pin("0V", N)\n',
        REVERSING,
        rungs(
            "with wire(OL1.trip.nc):",
            "    load(HM1)",
            "    sense(HM1.x1)",
            "with wire(HM1.hand):",
            "    with wire(CR2.nc): load(CR1)",
            "    with wire(CR1.nc): load(CR2)",
            "with wire(PB1, CR1, MD.aux.nc): load(MU)",
            "with wire(PB2, CR2, MU.aux.nc): load(MD)",
        ),
    ),
}


@pytest.mark.parametrize("case", RIGHT)
def test_a_trip_that_stops_the_motor_gets_no_warning(tmp_path: Path, case: str) -> None:
    built = build(tmp_path, drawing(*RIGHT[case]))
    assert warned(built) == []


CR2_BOTH = CR1_BOTH.replace("CR1", "CR2")
ONE_PLC = PLC.replace("\n", '.spare("Y2")\n')
OL2 = OL1.replace("OL1", "OL2")
STANDBY = 'PS1 = PowerSupply("PS1", volts_in="{}", volts_out="24vdc").pin(Earth, PE)\n'


def from_p(*rows: str) -> str:
    """Return a block from P to M with *rows*."""
    return rungs(*rows).replace("X, ret=N", "P, ret=M")


# CR1 has power while its supply is healthy. When it has none, its NC contact turns KM on past
# the trip contact. The devices and the rows stand beside a KM that feeds M1 through OL1.
WATCHED = {
    "another supply": (SECOND, rungs("load(CR1)"), from_p("with wire(CR1.nc): load(KM)")),
    "another supply, beside a button with the trip contact": (
        SECOND,
        rungs("load(CR1)"),
        from_p("with wire(Or(And(PB1, OL1.trip.nc), CR1.nc)): load(KM)"),
    ),
    "the lines": (
        "",
        "with power(L1, L2): load(CR1)\n",
        rungs("with wire(CR1.nc): load(KM)"),
    ),
    **{
        f"a power supply{name}": (
            breaker + STANDBY.format("480vac"),
            f"with power(L1, L2){row}: load(PS1)\nwith power(PS1.pos, ret=PS1.neg): load(CR1)\n",
            rungs("with wire(CR1.nc): load(KM)"),
        )
        for name, row, breaker in (
            ("", "", ""),
            (" behind a breaker", ", wire(DS1)", 'DS1 = Breaker("DS1", poles=2)\n'),
        )
    },
    "a breaker of its own": (
        'CB3 = Breaker("CB3", poles=1)\n',
        rungs("with wire(CB3): load(CR1)"),
        rungs("with wire(CR1.nc): load(KM)"),
    ),
    "another supply, with an off delay": (
        SECOND + 'TR1 = TimerRelay("TR1", off_delay="5 s", timed="NC")\n',
        rungs("load(TR1)"),
        from_p("with wire(TR1.nc): load(KM)"),
    ),
    "another supply, with a second relay": (
        SECOND + CR2_BOTH,
        rungs("load(CR1)", "with wire(CR1): load(CR2)"),
        from_p("with wire(CR2.nc): load(KM)"),
    ),
}


@pytest.mark.parametrize("case", WATCHED)
def test_a_relay_that_can_lose_its_power_stops_nothing(tmp_path: Path, case: str) -> None:
    devices, relay, coil = WATCHED[case]
    rows = relay + coil + ("" if "OL1.trip" in coil else rungs(LAMP_ROW))
    used = "".join(x for tag, x in (("CR1", CR1_BOTH), ("PL1", LAMP)) if tag in rows)
    text = drawing(SINGLE + used + devices, SINGLE_ROWS, rows)
    (finding,) = warned(build(tmp_path, text))
    assert finding.message.startswith("OL1.trip.nc is not in series with KM.coil")


def test_a_second_contactor_that_runs_on_another_supply_stays_on(tmp_path: Path) -> None:
    text = drawing(
        SINGLE + SECOND + CR1_BOTH + 'K2 = Contactor("K2")\n',
        LINES
        + "with power(A, B, C), wire(KM): feed(OL1.poles)\n"
        + "with power(A, B, C), wire(K2): feed(OL1.poles)\n"
        + "with power(OL1.poles): load(M1)\n",
        rungs("load(CR1)", "with wire(PB1, OL1.trip.nc): load(KM)")
        + from_p("with wire(CR1.nc): load(K2)"),
    )
    (finding,) = warned(build(tmp_path, text))
    assert finding.message.endswith("A trip of OL1 would not stop K2.")


# KM feeds M1 through OL1, and it stays on when OL1 trips.
SINGLE_FAULTS = {
    "a relay that the trip turns on from another supply": (
        SECOND + CR1_BOTH,
        "",
        rungs("with wire(OL1.trip.no): load(CR1)") + from_p("with wire(PB1, CR1.nc): load(KM)"),
    ),
    # The fuse feeds PB1 already, so the program reads the same before and after the trip.
    "a relay beside a fuse, at a PLC input": (
        ONE_PLC + CR1_BOTH + CR2_BOTH + 'FU2 = Fuse("FU2")\n',
        "",
        rungs(
            "with wire(OL1.trip.nc): load(CR1)",
            "with wire(CR1.nc): load(CR2)",
            "with wire(Or(FU2, CR2), PB1): sense(PLC1.x1)",
            "with wire(PLC1.y1): load(KM)",
        ),
    ),
    "a relay behind one that is always on, at a PLC input": (
        ONE_PLC + CR1_BOTH + CR2_BOTH + CR2_BOTH.replace("CR2", "CR3"),
        "",
        rungs(
            "with wire(OL1.trip.nc): load(CR1)",
            "with wire(CR1.nc): load(CR2)",
            "load(CR3)",
            "with wire(Or(PB1, And(CR3.nc, CR2))): sense(PLC1.x1)",
            "with wire(PLC1.y1): load(KM)",
        ),
    ),
    # The PLC loses the supply of a button. It reads the same as when nobody presses the button.
    "the supply of a button at a PLC input": (
        ONE_PLC + LAMP + STANDBY.format("24vdc"),
        "",
        rungs("with wire(OL1.trip.nc): load(PS1)", "with wire(PLC1.y1): load(KM)")
        + "with power(PS1.pos), wire(PB1): sense(PLC1.x1)\n"
        + "with power(PS1.pos, ret=PS1.neg): load(PL1)\n",
    ),
    # The PLC does learn of the trip here. The check follows no relay that has to turn on.
    "a relay that turns on when the trip stops another one, at a PLC input": (
        ONE_PLC + CR1_BOTH + CR2_BOTH,
        "",
        rungs(
            "with wire(OL1.trip.nc): load(CR1)",
            "with wire(CR1.nc): load(CR2)",
            "with wire(CR2): sense(PLC1.x1)",
            "with wire(PLC1.y1): load(KM)",
        ),
    ),
    "a relay that the trip turns on, with its NC contact at a drive": (
        DRIVE + CR1_BOTH,
        DRIVE_ROWS,
        rungs(
            "with wire(OL1.trip.no): load(CR1)",
            "with wire(CR1.nc): sense(VFD1.run)",
            "with wire(VFD1.ok): load(KM)",
        ),
    ),
    # No source reaches the point between the coil and the lamp.
    "a coil in series with a lamp": (
        LAMP + 'PL2 = PilotLight("PL2").pin("X2", N)\nKM.pin("A2", PL2["X1"])\n',
        "",
        rungs(LAMP_ROW) + "with power(X), wire(PB1): load(KM)\n",
    ),
    # The module lives on its second input.
    "one of the two supplies of a redundancy module": (
        'RM1 = Redundant("RM1").pin("B+", X).pin("B-", N)\n',
        "",
        rungs("with wire(OL1.trip.nc): load(RM1.a)")
        + "with power(RM1.pos, ret=RM1.neg), wire(PB1): load(KM)\n",
    ),
    # M2 runs on in star, so its speed switch stays closed.
    "the delta contactor of a fan that runs on in star": (
        'KW, KS = Contactor("KW"), Contactor("KS")\nKD = Contactor("KD")\n'
        'CB2, M2 = Breaker("CB2", poles=3), Wound("M2", speed_switch="NO").pin(Earth, PE)\n',
        "with power(L1, L2, L3), wire(CB2) as (D, E, F): ...\n"
        "with power(D, E, F), wire(KW) as (U1, V1, W1): ...\n"
        "with power(E, F, D), wire(KD) as (U2, V2, W2): ...\n"
        "with power(U2, V2, W2): feed(KS.poles)\n"
        'KS.pin("2T1", KS["4T2"]).pin("4T2", KS["6T3"])\n'
        'M2.pin({"U1": U1, "V1": V1, "W1": W1, "U2": U2, "V2": V2, "W2": W2})\n',
        rungs(
            "load(KW)",
            "with wire(PB2): load(KS)",
            "with wire(OL1.trip.nc): load(KD)",
            "with wire(PB1, M2.speed): load(KM)",
        ),
    ),
    # M2 runs on with half of its windings, or at its low speed.
    "one of the two contactors of a motor with six leads": (
        'KA, KB = Contactor("KA"), Contactor("KB")\n'
        'CB2, M2 = Breaker("CB2", poles=3), Halves("M2", speed_switch="NO").pin(Earth, PE)\n',
        "with power(L1, L2, L3), wire(CB2) as (D, E, F): ...\n"
        "with power(D, E, F), wire(KA) as (A1, A2, A3): ...\n"
        "with power(D, E, F), wire(KB) as (B1, B2, B3): ...\n"
        'M2.pin({"T1": A1, "T2": A2, "T3": A3, "T7": B1, "T8": B2, "T9": B3})\n',
        rungs(
            "load(KA)",
            "with wire(OL1.trip.nc): load(KB)",
            "with wire(PB1, M2.speed): load(KM)",
        ),
    ),
    "one of the two output banks of a PLC module": (
        'PLC1 = Banks("PLC1").pin("V1", X)\n',
        "",
        rungs(
            "load(PLC1.logic)",
            "load(PLC1.bank1)",
            "with wire(OL1.trip.nc): load(PLC1.bank2)",
            "with wire(PLC1.y1, PB1): load(KM)",
        ),
    ),
    "one of the two channels of a solid-state relay": (
        LAMP + 'SS1 = TwoRelays("SS1")\n',
        "",
        rungs(
            "with wire(OL1.trip.nc): load(SS1.in1)",
            "load(SS1.in2)",
            "with wire(SS1.out1): load(PL1)",
            "with wire(PB1, SS1.out2): load(KM)",
        ),
    ),
    "one of the two channels of a converter": (
        LAMP + 'PS1 = Converters("PS1")\n',
        "",
        rungs("with wire(OL1.trip.nc): load(PS1.a)", "load(PS1.b)")
        + "with power(PS1.out1, ret=N): load(PL1)\n"
        + "with power(PS1.out2, ret=N), wire(PB1): load(KM)\n",
    ),
    # The backup supply can keep the relay of the drive on.
    "the lines of a drive with a backup supply": (
        CR1_BOTH + 'KL, CB2 = Contactor("KL"), Breaker("CB2", poles=3)\n'
        'VFD1 = Backed("VFD1").pin(Earth, PE)\n' + M1.replace("M1", "M2"),
        "with power(L1, L2, L3), wire(CB2, KL): load(VFD1.input)\n"
        "with power(VFD1.output): load(M2)\n",
        rungs(
            "with wire(OL1.trip.nc): load(KL)",
            "load(VFD1.backup)",
            "with wire(PB1, VFD1.ok): load(KM)",
            "load(CR1)",
        ),
    ),
    # A motor that has lost one line runs on with the other two.
    "one line of a fan": (
        CR1_BOTH
        + 'CB2 = Breaker("CB2", poles=3)\nM2 = Motor("M2", speed_switch="NO").pin(Earth, PE)\n',
        "with power(L1, L2, L3), wire(CB2) as (D, E, F): ...\n"
        "with power(D), wire(CR1) as U: ...\n"
        "with power(U, E, F): load(M2)\n",
        rungs("with wire(OL1.trip.nc): load(CR1)", "with wire(PB1, M2.speed): load(KM)"),
    ),
}


@pytest.mark.parametrize("case", SINGLE_FAULTS)
def test_a_trip_that_leaves_one_contactor_on(tmp_path: Path, case: str) -> None:
    devices, power, control = SINGLE_FAULTS[case]
    text = drawing(SINGLE + devices, SINGLE_ROWS + power, control)
    (finding,) = warned(build(tmp_path, text))
    assert finding.message.startswith("OL1.trip.nc is not in series with KM.coil")


def test_a_standby_pump_starts_past_the_trip_contact_of_its_overload(tmp_path: Path) -> None:
    """The automatic path of the second pump has no trip contact. The first pump has one."""
    text = drawing(
        SINGLE
        + OL2
        + CR1_BOTH
        + 'K2 = Contactor("K2").mount(OL2)\n'
        + M1.replace("M1", "M2")
        + 'HS1 = Selector("HS1", positions="HAND AUTO", contacts="HAND")\n',
        SINGLE_ROWS + "with power(A, B, C), wire(K2, OL2): load(M2)\n",
        rungs(
            "with wire(OL1.trip.nc): load(CR1)",
            "with wire(CR1): load(KM)",
            "with wire(Or(And(HS1.hand, OL2.trip.nc), CR1.nc)): load(K2)",
        ),
    )
    (finding,) = warned(build(tmp_path, text))
    assert finding.message == "OL2.trip.nc is not in series with K2.coil"


# KM stays on when OL1 trips, and the check doesn't see it. The docstring of `checks.trips` names
# the first three as limits. The others are odd ways to wire a PLC.
MISSED = {
    "the battery of a UPS": (
        'UPS1 = Ups("UPS1")\n',
        rungs("with wire(OL1.trip.nc): load(UPS1)")
        + "with power(UPS1.pos, ret=UPS1.neg), wire(PB1): load(KM)\n",
    ),
    "a power supply with a resistor beside the trip contact": (
        'R1 = Resistor("R1")\n' + STANDBY.format("24vdc"),
        rungs("with wire(Or(R1, OL1.trip.nc)): load(PS1)")
        + "with power(PS1.pos, ret=PS1.neg), wire(PB1): load(KM)\n",
    ),
    "a coil with a resistor beside the trip contact": (
        'R1 = Resistor("R1")\n',
        rungs("with wire(PB1, Or(R1, OL1.trip.nc)): load(KM)"),
    ),
    "a PLC input that a second overload keeps off": (
        ONE_PLC + OL2.replace("\n", '.spare("poles")\n'),
        rungs(
            "with wire(OL1.trip.no, OL2.trip.no): sense(PLC1.x1)",
            "with wire(PLC1.y1): load(KM)",
        ),
    ),
    "a PLC input that a fuse feeds past the trip contact": (
        ONE_PLC + 'FU2 = Fuse("FU2")\n',
        rungs(
            "with wire(Or(FU2, OL1.trip.no), PB1): sense(PLC1.x1)",
            "with wire(PLC1.y1): load(KM)",
        ),
    ),
    "a PLC input behind a contact that is always open": (
        ONE_PLC + CR1_BOTH,
        rungs(
            "load(CR1)",
            "with wire(CR1.nc, OL1.trip.no): sense(PLC1.x1)",
            "with wire(PLC1.y1): load(KM)",
        ),
    ),
    "a PLC input that a button holds on": (
        ONE_PLC + CR1_BOTH,
        rungs(
            "with wire(OL1.trip.no): load(CR1)",
            "with wire(Or(PB1, CR1.nc)): sense(PLC1.x1)",
            "with wire(PLC1.y1): load(KM)",
        ),
    ),
    "a PLC that gets its supply only after the trip, through a relay": (
        ONE_PLC.replace('.pin("24V", X)', "") + CR1_BOTH,
        rungs(
            "with wire(OL1.trip.nc): load(CR1)",
            "with wire(CR1.nc): load(PLC1)",
            "with wire(OL1.trip.no): sense(PLC1.x1)",
            "with wire(PLC1.y1): load(KM)",
        ),
    ),
}


@pytest.mark.parametrize("case", MISSED)
def test_the_check_misses_some_contactors_that_stay_on(tmp_path: Path, case: str) -> None:
    devices, control = MISSED[case]
    assert warned(build(tmp_path, drawing(SINGLE + devices, SINGLE_ROWS, control))) == []


@pytest.mark.parametrize("case", [*FAULTS, *RIGHT])
def test_a_trip_only_takes_power_away(tmp_path: Path, case: str) -> None:
    """After a trip, the check knows only what is off. It never counts a mover as surely on."""
    model = model_of(tmp_path, drawing(*{**FAULTS, **RIGHT}[case][:3]))
    trips = Trips(model)
    assert trips._drop({}, trips.needs.keys()) == {}
    for rec in model.project.devices:
        for name, part in rec.parts.items():
            if isinstance(part, Through) and part.guards is not None:
                guard = throw_of(rec, name, bool(part.nc))[0]
                at = trips.after(rec, name, bool(part.nc))
                assert {x for mover, x in at.items() if mover != guard} <= {OFF, frozenset()}


# Buttons, relays and devices in the order in which one takes the power from the next.
DROPS = {
    "relays": (
        CR1 + CR2 + CR2.replace("CR2", "CR3"),
        rungs(
            "with wire(PB1): load(CR1)",
            "with wire(CR1.contact[1]): load(CR2)",
            "with wire(CR2.contact[1]): load(CR3)",
            "with wire(CR3.contact[1]): load(PL1)",
        ),
        {"CR1": OFF, "CR2": OFF, "CR3": OFF},
    ),
    "a soft starter that loses its start input": (
        'SS1 = SoftStarter("SS1").spare("poles")\n',
        rungs("load(SS1)", "with wire(PB1): sense(SS1.start)", "with wire(SS1.run): load(PL1)"),
        {"SS1": OFF},
    ),
    "a safety relay that loses a channel": (
        'SR1 = SafetyRelay("SR1").spare("S52", "S22", "S34", "S11", "S21")\n',
        rungs("load(SR1)", "with wire(PB1): sense(SR1.s12)", "with wire(SR1.out1): load(PL1)"),
        {"SR1": OFF},
    ),
    # The outputs of a PLC go with its supply, and `Engine.dead` lists them.
    "a PLC that loses its supply": (
        PLC.replace('.pin("24V", X)', "").replace("\n", '.spare("X1", "Y2")\n'),
        rungs("with wire(PB1): load(PLC1)", "with wire(PLC1.y1): load(PL1)"),
        {"PLC1": OFF},
    ),
    # The drawing doesn't have the program.
    "a PLC that loses an input": (
        PLC.replace("\n", '.spare("Y2")\n'),
        rungs("with wire(PB1): sense(PLC1.x1)", "with wire(PLC1.y1): load(PL1)"),
        {},
    ),
    # No position of a lever opens all its contacts.
    "a lever of a device that loses an input": (
        'HS1 = Station("HS1", positions="HAND AUTO", contacts="HAND")\n',
        rungs("with wire(PB1): sense(HS1.ready)", "with wire(HS1.hand): load(PL1)"),
        {"HS1": frozenset()},
    ),
    # The coil may get power from a place that the drawing doesn't show.
    "a relay whose coil nothing feeds": (
        CR1.replace("\n", '.spare("coil")\n'),
        rungs("with wire(PB1): load(PL1)"),
        {},
    ),
}


@pytest.mark.parametrize("case", DROPS)
def test_each_device_that_surely_loses_its_power_is_off(tmp_path: Path, case: str) -> None:
    devices, control, off = DROPS[case]
    model = model_of(tmp_path, drawing(LAMP + devices, LINES, control))
    trips = Trips(model)
    (button,) = [x.throw[0] for x in trips.circuit.poles if x.rec.tag == "PB1"]

    def dropped(place: frozenset[int]) -> dict[str, frozenset[int]]:
        at = trips._drop({button: place}, trips.needs.keys())
        moved = [
            (rec.tag, x) for rec in model.project.devices for x in at if f"({id(rec)}," in str(x)
        ]
        return {tag: at[x] for tag, x in moved if x != button}

    # A closed button says nothing about the relay after it, because its supply can be dead.
    assert dropped(ON) == {}
    assert dropped(OFF) == off


# A shop's own overload, with a face for a contact block. The heaters move the contacts of the block.
WITH_FACE = """\
from dataclasses import dataclass
from ferrule.device import Attach, ContactList, ContactOption

@dataclass(kw_only=True)
class WithFace(Overload):
    moves = {"poles": ("trip", "aux")}
    contact_list = ContactList("aux", family="aux")
    aux: ContactOption = ContactOption(None)
    front = Attach(kind="aux-front")

"""


def test_a_trip_opens_the_contacts_of_a_block_on_the_overload(tmp_path: Path) -> None:
    starter = STARTER.replace(
        'Overload("OL1")', 'WithFace("OL1").mount(AuxBlock(aux="NC NC"))'
    ).replace("OL1 =", 'PL1 = PilotLight("PL1")\nOL1 =', 1)
    spare = "with wire(OL1.aux[6].nc): load(PL1)"

    def named(down: str) -> list[str]:
        text = drawing(starter, REVERSING, rungs(UP, down, spare))
        text = text.replace("class TwoTrips", WITH_FACE + "class TwoTrips", 1)
        return [f.message for f in warned(build(tmp_path, text))]

    assert named(DOWN.replace("): load", ", OL1.aux[5].nc): load")) == []
    # Without the contact of the block in its rung, MD stays on.
    (message,) = named(DOWN)
    assert "A trip of OL1 would not stop MD." in message


# KM feeds the motor through OL1, KD feeds it past OL1, and KS joins the ends of the windings.
WYE_DELTA = (
    OL1
    + "".join(f'{k} = Contactor("{k}", aux="NC")\n' for k in ("KD", "KS"))
    + 'KM = Contactor("KM").mount(OL1)\nM1 = SixLead("M1")\n',
    LINES
    + "with power(A, B, C), wire(KM, OL1) as (U1, V1, W1): ...\n"
    + "with power(B, C, A), wire(KD) as (U2, V2, W2): ...\n"
    + "with power(U2, V2, W2): feed(KS.poles)\n"
    + 'KS.pin("2T1", KS["4T2"]).pin("4T2", KS["6T3"])\n'
    + 'M1.pin({"U1": U1, "V1": V1, "W1": W1, "U2": U2, "V2": V2, "W2": W2})\n',
)


@pytest.mark.parametrize(
    ("control", "left"),
    [
        (
            rungs(
                "with wire(PB1, OL1.trip.nc):",
                "    load(KM)",
                "    with wire(KS.aux.nc): load(KD)",
                "    with wire(KD.aux.nc): load(KS)",
            ),
            [],
        ),
        (
            rungs(
                "with wire(PB1):",
                "    with wire(OL1.trip.nc): load(KM)",
                "    with wire(KS.aux.nc): load(KD)",
                "    with wire(KD.aux.nc): load(KS)",
            ),
            [],
        ),
        (
            rungs(
                "with wire(PB1):",
                "    load(KM)",
                "    with wire(OL1.trip.nc):",
                "        with wire(KS.aux.nc): load(KD)",
                "        with wire(KD.aux.nc): load(KS)",
            ),
            ["OL1.trip.nc is not in series with KM.coil"],
        ),
    ],
    ids=["in the common line", "the main contactor only", "not the main contactor"],
)
def test_the_overload_of_a_wye_delta_starter_stops_the_main_contactor(
    tmp_path: Path, control: str, left: list[str]
) -> None:
    text = drawing(*WYE_DELTA, control)
    assert [f.message for f in warned(build(tmp_path, text))] == left


# KM feeds M1 through OL1 and M2 through OL2.
TWO_MOTORS = (
    OL1
    + OL1.replace("OL1", "OL2")
    + 'KM = Contactor("KM").mount(OL1)\n'
    + M1
    + M1.replace("M1", "M2"),
    LINES
    + "with power(A, B, C), wire(KM) as (D, E, F): ...\n"
    + "with power(D, E, F), wire(OL1): load(M1)\n"
    + "with power(D, E, F), wire(OL2): load(M2)\n",
)


@pytest.mark.parametrize(
    ("row", "left"),
    [
        ("with wire(PB1, OL1.trip.nc, OL2.trip.nc): load(KM)", []),
        (
            "with wire(PB1, Or(OL1.trip.nc, OL2.trip.nc)): load(KM)",
            [
                "OL1.trip.nc is not in series with KM.coil",
                "OL2.trip.nc is not in series with KM.coil. A trip of OL2 would not stop KM.",
            ],
        ),
    ],
    ids=["in series", "in parallel"],
)
def test_two_overloads_that_share_one_contactor(tmp_path: Path, row: str, left: list[str]) -> None:
    text = drawing(*TWO_MOTORS, rungs(row))
    assert sorted(f.message for f in warned(build(tmp_path, text))) == left


def test_an_overload_whose_trip_is_unused_gets_one_warning(tmp_path: Path) -> None:
    text = drawing(OL1 + PAIR.format("") + M1, REVERSING, rungs(*NO_TRIP))
    codes = [f.code for f in build(tmp_path, text).findings]
    assert codes.count("contacts-unused") == 1
    assert "guard-not-in-series" not in codes


# The trip stops a soft starter, or a drive that feeds two motors, through an input of it.
STARTED = (
    OL1 + 'MM = Contactor("MM")\nSS1 = SoftStarter("SS1").spare("Run")\n' + M1,
    LINES + "with power(A, B, C), wire(MM, SS1, OL1): load(M1)\n",
    rungs(
        "with wire(PB1): load(MM)",
        "load(SS1)",
        "with wire(PB2, OL1.trip.nc): sense(SS1.start)",
    ),
)
DRIVEN = (
    OL1
    + 'K1, K2 = Contactor("K1"), Contactor("K2")\n'
    + 'VFD1 = Vfd("VFD1").pin(Earth, PE)\n'
    + M1
    + M1.replace("M1", "M2"),
    LINES
    + "with power(A, B, C): load(VFD1)\n"
    + "with power(VFD1.output):\n"
    + "    with wire(K1, OL1): load(M1)\n"
    + "    with wire(K2): load(M2)\n",
    rungs(
        "with wire(PB1): load(K1)",
        "with wire(PB2): load(K2)",
        "with wire(OL1.trip.nc): sense(VFD1.run)",
    ),
)


@pytest.mark.parametrize("text", [STARTED, DRIVEN], ids=["a soft starter", "a drive"])
def test_the_build_cannot_tell_what_stops_a_drive(
    tmp_path: Path, text: tuple[str, str, str]
) -> None:
    assert warned(build(tmp_path, drawing(*text))) == []


def test_a_soft_starter_that_the_trip_starts_keeps_its_bypass_on(tmp_path: Path) -> None:
    control = rungs(
        "load(SS1)",
        "with wire(OL1.trip.no): sense(SS1.start)",
        "with wire(SS1.run): load(KB)",
    )
    text = drawing(BYPASSED + 'SS1 = SoftStarter("SS1")\n', SOFT_ROWS, control)
    (finding,) = warned(build(tmp_path, text))
    assert finding.message.endswith("A trip of OL1 would not stop KB.")


def test_a_coil_that_a_button_shorts_out_stays_on(tmp_path: Path) -> None:
    """For the engine, the resistor feeds nothing. But a source reaches each lead of the coil."""
    text = drawing(
        OL1 + 'KM = Contactor("KM").mount(OL1)\nPL1, R1 = PilotLight("PL1"), Resistor("R1")\n' + M1,
        LINES + "with power(A, B, C), wire(KM, OL1): load(M1)\n",
        rungs("with wire(OL1.trip.nc): load(PL1)", "with wire(R1) as SHORT: load(KM)")
        + 'PB1.pin("13", SHORT).pin("14", N)\n',
    )
    (finding,) = warned(build(tmp_path, text))
    assert finding.message == "OL1.trip.nc is not in series with KM.coil"


def test_the_trip_in_the_return_of_one_coil(tmp_path: Path) -> None:
    control = "with power(N), wire(OL1.trip.nc) as BACK: ...\n" + rungs(NO_TRIP[0]).replace(
        "ret=N", "ret=BACK"
    )
    (finding,) = warned(build(tmp_path, drawing(STARTER, REVERSING, control + rungs(DOWN))))
    assert "would not stop MD." in finding.message
    assert finding.hint.endswith("ahead of their rows, or in their common return")


def test_the_hint_puts_an_nc_side_that_no_row_uses(tmp_path: Path) -> None:
    lamp = 'PL1 = PilotLight("PL1")\n'
    control = rungs(*NO_TRIP, "with wire(OL1.trip.no): load(PL1)")
    (finding,) = warned(build(tmp_path, drawing(STARTER + lamp, REVERSING, control)))
    assert finding.hint.startswith("put OL1.trip.nc in a place that MD.coil and MU.coil share")


def test_the_hint_for_one_contactor_gives_the_row(tmp_path: Path) -> None:
    text = drawing(*TWO_MOTORS, rungs("with wire(PB1, Or(OL1.trip.nc, OL2.trip.nc)): load(KM)"))
    assert sorted(f.hint for f in warned(build(tmp_path, text))) == [
        f"put {ol}.trip.nc in series with KM.coil: with wire(..., {ol}.trip.nc): load(KM.coil)"
        for ol in ("OL1", "OL2")
    ]


def test_a_contactor_with_two_coils_is_named_once(tmp_path: Path) -> None:
    text = drawing(
        OL1 + 'RV1 = TwoCoils("RV1")\n' + M1,
        LINES
        + "with power(A, B, C), wire(OL1) as (D, E, F): ...\n"
        + "with power(D, E, F), wire(RV1.fp): load(M1)\n"
        + "with power(F, E, D), wire(RV1.rp): load(M1)\n",
        rungs(
            "with wire(OL1.trip.no): load(PL1)",
            "with wire(PB1): load(RV1.rev)",
            "with wire(PB2): load(RV1.fwd)",
        ),
    ).replace("    CB1 =", '    PL1 = PilotLight("PL1")\n    CB1 =')
    # The devices have other ids in each build, and the order of the coils stays.
    messages = {warned(build(tmp_path, text))[0].message for _ in range(6)}
    assert messages == {
        "OL1.trip.nc is not in series with RV1.fwd or RV1.rev. A trip of OL1 would not stop RV1."
    }
