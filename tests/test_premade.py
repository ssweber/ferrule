"""Pre-made cables and ZIPLink (decisions #227).

A pre-made piece whose connector fixes which core carries which pin is a
Device that you mount: a cordset, an extension, a ZIPLink cable. A field
cable whose rows choose the cores stays a `Cable`.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_build import build_all, caret_text
from test_strips import wires

import ferrule
from ferrule.bom import bom
from ferrule.built import BuiltProject
from ferrule.fieldlist import field_list

# A card whose input X1 plugs into a feed-through, directly or through a cable with two
# plugs. In ferrule, the plug is the side that hands its wire to its mate.
TIED = """\
from ferrule import *
from ferrule.hardware.generic import *

class Card(Device):
    x = Input("X1", symbol="plc_input")
    c = Return("C1")
    zl = Attach("X1", kind="zl1", plug=True)

class Feed(Device):
    path = Through("1", "2")
    zl = Attach("2", kind="zl1")

class Lead(Device):
    a = Pin("A")
    card = Attach("A", kind="zl1")
    module = Attach("A", kind="zl1", plug=True)

MAIN = Location("Main")
P, N = Rail("P"), Rail("N")
with MAIN:
    LS1 = LimitSwitch("LS1")
    D1 = Card("D1")
    F1 = Feed("F1")
"""


def tied(mount: str, row: str) -> str:
    """Return the drawing TIED with *mount* in Main and *row* on sheet S."""
    return (
        TIED
        + f"    {mount}\n"
        + 'with Sheet("S"):\n    with power(P, ret=N):\n'
        + f"        {row}\n"
        + '    D1.pin("C1", N)\n'
    )


def ends(built: BuiltProject) -> set[tuple[str, str]]:
    return {w[:2] for w in wires(built)}


# ── A row between two pins that mounting ties together ────────────────


def test_a_step_between_two_tied_pins_builds_no_wire(tmp_path: Path) -> None:
    # The row passes from F1:2 to D1:X1, and mounting ties the two. They are one point
    # already, so the step lands no wire and the build reports nothing.
    _, built = build_all(tmp_path, tied("D1.mount(F1)", "with wire(LS1, F1): sense(D1)"))
    assert built.findings == []
    assert ends(built) == {("P", "LS1:13"), ("LS1:14", "F1:1"), ("N", "D1:C1")}


def test_a_step_through_a_piece_with_two_plugs_builds_no_wire(tmp_path: Path) -> None:
    # L1 ties D1:X1 to F1:2 through its pin A, and the step from F1:2 to D1:X1 lands nothing.
    _, built = build_all(
        tmp_path, tied('L1 = Lead("L1")\n    D1.mount([L1, F1])', "with wire(LS1, F1): sense(D1)")
    )
    assert built.findings == []
    assert ends(built) == {("P", "LS1:13"), ("LS1:14", "F1:1"), ("N", "D1:C1")}


def test_a_wire_to_a_plug_pin_lands_on_the_last_socket_under_it(tmp_path: Path) -> None:
    # D1:X1 sits in L1's socket, and L1:A sits in F1's. The wire lands on F1:2.
    _, built = build_all(
        tmp_path, tied('L1 = Lead("L1")\n    D1.mount([L1, F1])', "with wire(LS1): sense(D1)")
    )
    # Nothing passes through F1, so its pin 1 is the one finding.
    assert [f.message for f in built.findings] == ["F1:1 is unconnected"]
    assert ("LS1:14", "F1:2") in ends(built)


# ── A field cable that you buy ────────────────────────────────────────

FIELD = """\
from ferrule import *
from ferrule.hardware.generic import *
class Prox3(Cable):
    part = "P3-22"
    maker = "Cableco"
    catalog = "3-core 22 AWG cable"
    cores = ("BN", "BU", "BK")
MAIN, MACH = Location("Main"), Location("Machine")
P, N = Rail("P"), Rail("N")
CBL3 = Prox3("CBL3", "Prox", ends=(MAIN, MACH){cores})
with MAIN:
    R1 = ControlRelay("R1").pin(Return, N).unused("contact")
with MACH:
    PRS1 = Sensor("PRS1").pin(Return, CBL3.BU)
with Sheet("S"):
    with power(N): feed(CBL3.BU)
    with power(P):
        with wire(CBL3.BN, PRS1, CBL3.BK): load(R1)
"""


def test_a_cable_class_states_its_part_and_cores(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, FIELD.format(cores=""))
    assert built.findings == []
    (cable,) = built.cables
    assert (cable.part, cable.maker, cable.catalog) == ("P3-22", "Cableco", "3-core 22 AWG cable")
    assert cable.cores == ("BN", "BU", "BK")
    assert ("P3-22", "Cable", "Cableco", "3-core 22 AWG cable", "1", "CBL3") in bom(built)


def test_cores_on_a_class_that_states_them_is_an_error(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, FIELD.format(cores=", cores=4"))
    (found,) = built.findings
    assert (found.code, found.frames[0].label) == ("cable-cores", "Prox3 states its cores")
    assert caret_text(found) == "cores=4"
    assert built.cables[0].cores == ("BN", "BU", "BK")


def test_a_plain_cable_has_an_empty_bom_line(tmp_path: Path) -> None:
    text = FIELD.replace("= Prox3(", "= Cable(").format(cores=', cores=["BN", "BU", "BK"]')
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert ("", "Cable", "", "", "1", "CBL3") in bom(built)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("part = 7", "Bad.part: 7 is not text"),
        ('catalog = " "', "Bad.catalog: the text is blank"),
        ("part: str = 'X'", "Bad.part: write it as a plain class attribute"),
        ("cores = 0", "Bad.cores: 0 is not a number of cores or a list of them"),
        ('cores = "BN"', "Bad.cores: 'BN' is not a number of cores"),
    ],
)
def test_a_cable_class_with_a_fact_it_cannot_read_stops_the_class(body: str, message: str) -> None:
    with pytest.raises(TypeError, match=re.escape(message)):
        exec(f"class Bad(Cable):\n    {body}\n", {"Cable": ferrule.Cable})


# ── Pre-made cables span Locations ────────────────────────────────────

SPAN = """\
from ferrule import *
from ferrule.hardware.generic import *
class CylSwitch(Sensor, connector=M8_3):
    part = "CPS9Q-AP-F"
class M8Cord(Cordset, connector=M8_3):
    part = "CD08-0A-020-A1"
class Prox18(Sensor, connector=M12_4):
    part = "PROX18"
class M12Ext(Extension, connector=M12_4):
    part = "EXT12"
class M12Receptacle(Cordset, connector=M12_4):
    part = "RCPT12"
MAIN, MACH = Location("Main"), Location("Machine")
P, N = Rail("P"), Rail("N")
with MAIN:
    R1 = ControlRelay("R1").unused("contact")
{main}
with MACH:
{mach}
with Sheet("S"):
    with power(P, ret=N):
{rows}
"""


def span(main: str, mach: str, rows: str) -> str:
    """Return the drawing SPAN with *main* in Main, *mach* in Machine and *rows* on sheet S."""

    def body(text: str) -> str:
        return "\n".join(f"    {line}" for line in text.splitlines()) or "    pass"

    rows = "\n".join(f"        {line}" for line in rows.splitlines())
    return SPAN.format(main=body(main), mach=body(mach), rows=rows)


def test_a_cordset_on_a_machine_sensor_is_in_the_cable_column(tmp_path: Path) -> None:
    text = span("", 'LS1 = CylSwitch("LS1", "Clamp").mount(M8Cord())', "with wire(LS1): load(R1)")
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    rows = {(r[0], r[1], r[3], r[4], r[5]) for r in field_list(built)}
    assert ("Main", "R1:A1", "LS1:BK", "LS1:BK", "Machine") in rows
    assert ("Machine", "LS1:BK", "LS1:BK", "R1:A1", "Main") in rows


def test_a_cordset_lead_takes_one_wire_and_the_build_chains_the_next(tmp_path: Path) -> None:
    # A flying lead lands once. The second load's wire leaves the first load instead.
    text = span(
        'R2 = ControlRelay("R2").unused("contact")',
        'LS1 = CylSwitch("LS1").mount(M8Cord())',
        "with wire(LS1):\n    load(R1)\n    load(R2)",
    )
    _, built = build_all(tmp_path, text)
    assert [(f.code, f.level, f.problem) for f in built.findings] == [
        ("chained", "info", "LS1:BK is chained to R1:A1, R2:A1.")
    ]
    assert {("LS1:BK", "R1:A1"), ("R1:A1", "R2:A1")} <= ends(built)


def test_a_double_ended_cable_runs_from_a_machine_to_a_panel(tmp_path: Path) -> None:
    # The sensor and the extension are on the machine. The extension plugs into a panel
    # receptacle with flying leads in Main, and the panel wires land on those leads.
    text = span(
        "RCPT = M12Receptacle()",
        'LS2 = Prox18("LS2", "Part present").mount([M12Ext(), RCPT])',
        "with wire(LS2): load(R1)",
    )
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert ("LS2:BK", "R1:A1") in ends(built)
    rows = {(r[0], r[1], r[3], r[4], r[5], r[6]) for r in field_list(built)}
    assert ("Main", "R1:A1", "LS2:BK", "LS2:BK", "Machine", "LS2") in rows
    lines = bom(built)
    assert ("EXT12", "Extension", "", "", "1", "LS2") in lines
    assert ("RCPT12", "Cordset", "", "", "1", "LS2") in lines
