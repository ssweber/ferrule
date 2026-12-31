"""The warning about each contactor that still feeds a motor through an overload that has tripped."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_build import build_text
from test_field_box import line_of
from test_resolve import reverse, shuffle

import ferrule
from ferrule.built import BuiltProject
from ferrule.findings import Finding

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
    types = "".join(f"\n{code}" for name, code in SHOP.items() if f"= {name}(" in devices)
    if types:
        types = f"from dataclasses import dataclass\nfrom ferrule.parts import Host\n{types}\n"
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
# Each drawing leaves the contactors in the list on when OL1 trips.
FAULTS = {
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
    # CR1 stops both contactors, but the build doesn't follow a relay that the trip turns on.
    "the NC contact of a relay that the trip turns on": (
        STARTER + CR1.replace("NO NO", "NC"),
        REVERSING,
        rungs("with wire(OL1.trip.no): load(CR1)", "with wire(CR1.nc):")
        + "".join(f"        {row}\n" for row in NO_TRIP),
        ["MD", "MU"],
    ),
    # CR1 needs the trip and CR2, and the trip stops CR2. The build doesn't follow CR1, because
    # the trip feeds it.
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
        ["MD"],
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
