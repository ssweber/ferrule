"""Pre-made cables and ZIPLink.

A pre-made piece whose connector fixes which core carries which pin is a
Device that you mount: a cordset, an extension, a ZIPLink cable. A field
cable whose rows choose the cores stays a `Cable`.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from refused import refused
from test_build import build_all, caret_text
from test_strips import wires

import ferrule
from ferrule.bom import bom
from ferrule.built import BuiltProject
from ferrule.fieldlist import field_list
from ferrule.grid.page import package
from ferrule.iolist import io_list
from ferrule.style import STYLE
from ferrule.terminallist import terminal_list

# A card whose input X1 plugs into a feed-through, directly or through a cable with two
# plugs. In ferrule, the plug is the side that hands its wire to its mate.
TIED = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Input, Pin, Through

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
P, N = Rail.supply("P", neutral="N", volts="24vdc")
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
    _, built = build_all(tmp_path, tied("D1.mount(F1)", "with wire(LS1.no, F1): sense(D1)"))
    assert built.findings == []
    assert ends(built) == {("P", "LS1:13"), ("LS1:14", "F1:1"), ("N", "D1:C1")}


def test_a_step_through_a_piece_with_two_plugs_builds_no_wire(tmp_path: Path) -> None:
    # L1 ties D1:X1 to F1:2 through its pin A, and the step from F1:2 to D1:X1 lands nothing.
    _, built = build_all(
        tmp_path,
        tied('L1 = Lead("L1")\n    D1.mount([L1, F1])', "with wire(LS1.no, F1): sense(D1)"),
    )
    assert built.findings == []
    assert ends(built) == {("P", "LS1:13"), ("LS1:14", "F1:1"), ("N", "D1:C1")}


def test_a_wire_to_a_plug_pin_lands_on_the_last_socket_under_it(tmp_path: Path) -> None:
    # D1:X1 sits in L1's socket, and L1:A sits in F1's. The wire lands on F1:2.
    _, built = build_all(
        tmp_path, tied('L1 = Lead("L1")\n    D1.mount([L1, F1])', "with wire(LS1.no): sense(D1)")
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
P, N = Rail.supply("P", neutral="N", volts="24vdc")
CBL3 = Prox3("CBL3", "Prox", ends=(MAIN, MACH){cores})
with MAIN:
    R1 = ControlRelay("R1").pin(Return, N).spare("contact")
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
        ("part: str = 'X'", "Bad.part: the annotation makes part a keyword of the declaration"),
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
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with MAIN:
    R1 = ControlRelay("R1").spare("contact")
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


def test_a_cordset_lead_takes_one_wire_and_a_chain_goes_on_from_the_first_load(
    tmp_path: Path,
) -> None:
    text = span(
        'R2 = ControlRelay("R2").spare("contact")',
        'LS1 = CylSwitch("LS1").mount(M8Cord())',
        "with wire(LS1):\n    load(R1)\n    load(R2)",
    )
    _, built = build_all(tmp_path, text)
    assert [(f.code, f.level, f.problem) for f in built.findings] == [
        ("screw-full", "warning", "LS1:BK has 2 wires, and the screw accepts 1.")
    ]
    assert {("LS1:BK", "R1:A1"), ("LS1:BK", "R2:A1")} <= ends(built)
    _, built = build_all(tmp_path, text.replace("with wire(LS1):", "with wire(LS1), chain():"))
    assert not built.findings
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


# ── ZIPLink ────────────────────────────────────────────────────────────

ZIP = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import *
MAIN, MACH = Location("Main"), Location("Machine")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
PE = Rail.earth("PE")
SPARE = ("X3", "X4", "C2", "X5", "X6", "X7", "X8", "V1", "Y1", "Y2", "Y3", "Y4", "V2")
with MAIN:
    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE).spare("ETH", "24vdc", "0V", *SPARE)
    PLC1.spare("Y5", "Y6", "C0")
    ZL1 = {module}.mount([ZL_C0_CBL20(), PLC1])
with MACH:
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1.no): sense(PLC1.x[1])
        with wire(LS2.no, {second}): sense(PLC1.x[2])
    PLC1.pin("C1", N)
"""


def zip_text(module: str = 'ZL_RTB20("ZL1")', second: str = "ZL1[13]") -> str:
    """Return the drawing ZIP with *module* declared as ZL1 and *second* in LS2's header."""
    return ZIP.format(module=module, second=second)


# The module's marks for a C0-10DD2E-D on the ZL-C0-CBL20 label sheet, page 1: the upper row
# is terminals 1-10, and the lower row 11-20. The sheet prints "--" on terminal 16, which no
# pin of the card reaches, and the module keeps its number there.
LABELS = "C2 X5 X6 X7 X8 Y4 V2 Y5 Y6 C0".split() + "C1 X1 X2 X3 X4 16 V1 Y1 Y2 Y3".split()


def test_a_wire_to_a_ziplinked_input_lands_on_the_module(tmp_path: Path) -> None:
    # X1 is position 2 of the CPU's connector, and the cable takes position 2 to terminal 12,
    # which the card's label marks X1. The header may name the terminal by its number, as
    # LS2's does. C1's .pin() lands on terminal 11, marked C1.
    _, built = build_all(tmp_path, zip_text())
    assert built.findings == []
    assert ends(built) == {
        ("P", "LS1:13"),
        ("LS1:14", "ZL1:X1"),
        ("P", "LS2:13"),
        ("LS2:14", "ZL1:X2"),
        ("N", "ZL1:C1"),
        ("PE", "PLC1:GRD"),
    }


def test_the_module_takes_the_labels_of_its_card(tmp_path: Path) -> None:
    # Sam: "Yes you apply the cards labels they give you like a sheet." A row names a marked
    # terminal after a dot, and the terminal list prints the marks.
    _, built = build_all(tmp_path, zip_text(second="ZL1.X2"))
    assert built.findings == []
    assert {("LS1:14", "ZL1:X1"), ("LS2:14", "ZL1:X2"), ("N", "ZL1:C1")} <= ends(built)
    strip = next(s for s in built.strips if s.tag == "ZL1")
    assert [t.marking for t in strip.terminals] == LABELS
    listed = [row[2] for row in terminal_list(built) if row[0] == "ZL1"]
    assert listed == LABELS


def test_a_list_in_the_declaration_wins_over_the_card_labels(tmp_path: Path) -> None:
    marks = [f"T{n}" for n in range(1, 21)]
    module = f'ZL_RTB20("ZL1", T=Terminals({marks!r}))'
    _, built = build_all(tmp_path, zip_text(module, "ZL1.T13"))
    assert built.findings == []
    assert {("LS1:14", "ZL1:T12"), ("LS2:14", "ZL1:T13"), ("N", "ZL1:T11")} <= ends(built)


def test_a_module_with_no_card_keeps_its_numbers(tmp_path: Path) -> None:
    text = (
        "from ferrule import *\nfrom ferrule.hardware.automationdirect import *\n"
        'MAIN = Location("Main")\n(P,) = Rail.supply("P")\nwith MAIN:\n    ZL1 = ZL_RTB20("ZL1")\n'
        'with Sheet("S"):\n    with power(P):\n        feed(ZL1[12])\n'
    )
    _, built = build_all(tmp_path, text)
    strip = next(s for s in built.strips if s.tag == "ZL1")
    assert [t.marking for t in strip.terminals] == [str(n) for n in range(1, 21)]
    assert ("P", "ZL1:12") in ends(built)


def test_a_label_list_of_the_wrong_length_is_a_finding(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, zip_text('ZL_RTB20("ZL1", T=Terminals(19))', "ZL1[13]"))
    found = [(f.code, f.message) for f in built.findings if f.code == "strip-item"]
    assert found == [("strip-item", "ZL_RTB20 has 20 terminals, and the groups hold 19")]


def test_the_ziplink_cable_takes_the_module_tag_and_has_bom_lines(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, zip_text())
    cable = next(d for d in built.devices if d.type == "ZL_C0_CBL20")
    assert (cable.tag, cable.premade) == ("ZL1", True)
    lines = bom(built)
    assert (
        "ZL-RTB20",
        "Strip",
        "AutomationDirect",
        "ZIPLink feedthrough connector module, 20-pole",
        "1",
        "ZL1",
    ) in lines
    assert [line[:2] for line in lines if line[5] == "ZL1"] == [
        ("ZL-RTB20", "Strip"),
        ("ZL-C0-CBL20", "BreakoutCable"),
    ]


def test_an_unwired_ziplinked_pin_is_unconnected(tmp_path: Path) -> None:
    # The module's terminal has no pin of its own, so the CPU's pin is reported, as it is
    # without a ZIPLink.
    text = zip_text().replace('    PLC1.pin("C1", N)\n', "")
    _, built = build_all(tmp_path, text)
    assert [(f.code, f.message) for f in built.findings] == [
        ("unconnected-pin", "PLC1:C1 is unconnected")
    ]
    # The terminal carries PLC1:C1, which is not spare, so the terminal list leaves its far end
    # empty. Terminal 16 carries no pin, and it is spare.
    rows = {row[2]: row[4] for row in terminal_list(built) if row[0] == "ZL1"}
    assert (rows["C1"], rows["X3"], rows["16"]) == ("", "spare", "spare")


def test_a_ziplink_to_a_module_in_another_box_is_no_mount_location(tmp_path: Path) -> None:
    # Sam: "even zip links you might take from a click to another box, even if it's a short run."
    old = '    ZL1 = ZL_RTB20("ZL1")'
    text = zip_text().replace(old, f"    pass\nwith MACH:\n{old}")
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert [(s.tag, s.location) for s in built.strips] == [("ZL1", "Machine")]


def test_a_cpu_whose_connector_holds_no_cable_is_fine(tmp_path: Path) -> None:
    # cordset-missing is for a sensor's connector only. The CPU's screws take the wires.
    text = zip_text().replace('    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])\n', "")
    text = text.replace("with wire(LS2.no, ZL1[13])", "with wire(LS2.no)")
    assert "ZL1" not in text
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    assert {("LS1:14", "PLC1:X1"), ("N", "PLC1:C1")} <= ends(built)


def test_a_device_mounted_on_a_strip_without_a_face_misfits(tmp_path: Path) -> None:
    text = zip_text('Strip("ZL1", T=Terminals(20))')
    _, built = build_all(tmp_path, text)
    assert "mount-misfit" in {f.code for f in built.findings}


# The groups of a declaration say how the user divides up the module's terminals. The cable still meets each
# terminal by its place, so a terminal in a bank has no pin of the cable on it.
BANKED = "ZL_RTB20 takes a plug on each terminal, and the groups put terminals {} in bank {}"


@pytest.mark.parametrize(
    ("items", "banks", "landed"),
    [
        ("S=Bank(2), T=Terminals(18)", [("1, 2", "S")], True),
        ("N=Bank(20)", [(", ".join(map(str, range(1, 21))), "N")], False),
        ("T=Terminals(10), N=Bank(10)", [(", ".join(map(str, range(11, 21))), "N")], False),
        (
            "A=Bank(10), J=Comb(), B=Bank(10)",
            [(", ".join(map(str, range(1, 11))), "A"), (", ".join(map(str, range(11, 21))), "B")],
            False,
        ),
    ],
    ids=["bank-first", "all-bank", "terminals-bank", "bank-comb-bank"],
)
def test_a_list_with_a_bank_keeps_each_terminal_at_its_place(
    tmp_path: Path, items: str, banks: list[tuple[str, str]], landed: bool
) -> None:
    _, built = build_all(tmp_path, zip_text(f'ZL_RTB20("ZL1", {items})', "ZL1[13]"))
    found = [f.message for f in built.findings if f.code == "strip-item"]
    assert found == [BANKED.format(places, bank) for places, bank in banks]
    if landed:
        assert {("LS1:14", "ZL1:12"), ("N", "ZL1:11")} <= ends(built)


# ── Outputs that walk the ends cross the ZIPLink cable ─────────────────


def test_the_io_list_reaches_the_device_on_a_ziplinked_terminal(tmp_path: Path) -> None:
    text = zip_text().replace('LS1 = LimitSwitch("LS1")', 'LS1 = LimitSwitch("LS1", "Door closed")')
    _, built = build_all(tmp_path, text)
    rows = {r[1]: r for r in io_list(built)}
    assert rows["x[1]"][3:] == ("Door closed", "X1", "1", "LS1", "Door closed")
    assert rows["x[2]"][6] == "LS2"


def test_the_field_list_reaches_the_cpu_through_the_ziplink(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, zip_text())
    rows = {(r[0], r[1], r[4], r[5], r[6]) for r in field_list(built)}
    assert ("Machine", "LS1:14", "ZL1:X1", "Main", "PLC1") in rows
    assert ("Main", "ZL1:X1", "LS1:14", "Machine", "LS1") in rows


def test_a_ziplink_to_a_module_in_another_box_is_in_the_field_list(tmp_path: Path) -> None:
    # Sam: "even zip links you might take from a click to another box, even if it's a short run."
    old = '    ZL1 = ZL_RTB20("ZL1")'
    text = zip_text().replace(old, f"    pass\nwith MACH:\n{old}")
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    rows = [r for r in field_list(built) if "ZL1:P1" in r[3]]
    assert rows == [
        ("Machine", "ZL1:C1", "N", "ZL1:P1-1", "PLC1:C1", "Main", "PLC1", ""),
        ("Machine", "ZL1:X1", "1", "ZL1:P1-2", "PLC1:X1", "Main", "PLC1", ""),
        ("Machine", "ZL1:X2", "2", "ZL1:P1-3", "PLC1:X2", "Main", "PLC1", ""),
        ("Main", "PLC1:C1", "N", "ZL1:P1-1", "ZL1:C1", "Machine", "", ""),
        ("Main", "PLC1:X1", "1", "ZL1:P1-2", "ZL1:X1", "Machine", "LS1", ""),
        ("Main", "PLC1:X2", "2", "ZL1:P1-3", "ZL1:X2", "Machine", "LS2", ""),
    ]


@pytest.mark.parametrize("marking", ["14", '"X3"'])
def test_a_spare_module_terminal_is_a_spare_cpu_pin(tmp_path: Path, marking: str) -> None:
    # A spare on either side of the cable is one spare. Terminal 14 is marked X3.
    text = zip_text().replace('SPARE = ("X3", ', "SPARE = (")
    mounted = ".mount([ZL_C0_CBL20(), PLC1])"
    text = text.replace(mounted, f"{mounted}.spare({marking})")
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    rows = {r[1]: r for r in io_list(built)}
    assert rows["x[3]"][6] == "spare"
    assert ("ZL1", "Main", "X3", "", "spare", "") in terminal_list(built)


# ── ZIPLinks for the 16-point CLICK cards ─────────────────────────────

CARD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import *
MAIN = Location("Main")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
PE = Rail.earth("PE")
with MAIN:
    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE).spare("C1..C2", "X1..X8", "Y1..Y6", "V1", "V2")
    PLC1.spare("C0", "ETH", "24vdc", "0V")
    D1 = {card}("D1", cpu=PLC1).spare({spares})
    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), D1])
    {field}
with Sheet("S", show=[PLC1]):
    with power(P, ret=N):
        {row}
    D1.pin("C1", N)
"""

# The marks for each card on the ZL-C0-CBL20 label sheet, page 1, terminals 1-20: the upper
# row, then the lower row.
# https://cdn.automationdirect.com/static/manuals/ziplinks/labelsheets/ZL-C0-CBL20.pdf
# The C0-16TD2's spares name output pins, such as "2", not parts. Each part y[n] includes V1,
# so `.spare("y[2]")` would mark V1 as a spare too.
CARDS = {
    "C0_16ND3": (
        "C2 5 6 7 8 C4 13 14 15 16 C1 1 2 3 4 C3 9 10 11 12",
        '"x[2..16]", "C2..C4"',
        'LS1 = LimitSwitch("LS1")',
        "with wire(LS1.no): sense(D1.x[1])",
        ("LS1:14", "ZL1:1"),
    ),
    "C0_16TD2": (
        "C1 5 6 7 8 C2 13 14 15 16 V1 1 2 3 4 V2 9 10 11 12",
        ", ".join(f'"{n}"' for n in range(2, 17)) + ', "V2", "C2"',
        'H1 = Horn("H1")',
        "with wire(D1.y[1]): load(H1)",
        ("ZL1:1", "H1:A1"),
    ),
}


def card_text(card: str) -> str:
    """Return the drawing CARD for *card*, with its spares, its field device and its row."""
    _, spares, field, row, _ = CARDS[card]
    return CARD.format(card=card, spares=spares, field=field, row=row)


@pytest.mark.parametrize("card", list(CARDS))
def test_a_16_point_card_lands_its_row_on_the_module_terminal_under_its_pin(
    tmp_path: Path, card: str
) -> None:
    marks, *_, landed = CARDS[card]
    _, built = build_all(tmp_path, card_text(card))
    assert built.findings == []
    assert landed in ends(built)
    strip = next(s for s in built.strips if s.tag == "ZL1")
    assert [t.marking for t in strip.terminals] == marks.split()


@pytest.mark.parametrize("card", list(CARDS))
def test_a_16_point_card_has_its_bom_line_and_the_ziplink_lines(tmp_path: Path, card: str) -> None:
    _, built = build_all(tmp_path, card_text(card))
    lines = bom(built)
    part = card.replace("_", "-")
    assert [line[:2] for line in lines if line[5] in ("D1", "ZL1")] == [
        (part, "PlcModule"),
        ("ZL-RTB20", "Strip"),
        ("ZL-C0-CBL20", "BreakoutCable"),
    ]


def nd3_spare(spare: str) -> str:
    """Return the C0-16ND3 drawing with input 3 left out of the card's spares, and `ZL1.spare(spare)`."""
    text = card_text("C0_16ND3").replace('"x[2..16]"', '"x[2]", "x[4..16]"')
    mounted = ".mount([ZL_C0_CBL20(), D1])\n"
    return text.replace(mounted, f"{mounted}    ZL1.spare({spare})\n")


@pytest.mark.parametrize(
    ("spare", "code"),
    [('"3"', "unknown-part"), ("ZL1[14]", "pin-what")],
    ids=["string", "terminal"],
)
def test_a_spare_hint_on_a_numbered_card_gives_the_place_that_the_label_is_on(
    tmp_path: Path, spare: str, code: str
) -> None:
    # Terminal 14 is marked 3, and terminal 3 is marked 6. A number names the place, so the
    # hint writes 14. Following a hint of 3 would mark input 6 as the spare.
    text = nd3_spare(spare)
    _, built = build_all(tmp_path, text)
    hints = [f.hint for f in built.findings if f.code == code]
    assert hints == ["write 14"]
    _, built = build_all(tmp_path, text.replace(f".spare({spare})", ".spare(14)"))
    assert built.findings == []


def test_the_spares_that_a_hint_lists_on_a_numbered_card_are_places(tmp_path: Path) -> None:
    # Each label of the card, as .spare() reads it: the text for C1 to C4, and the place for
    # each number. So input 3 is listed as 14.
    _, built = build_all(tmp_path, nd3_spare('"Z9"'))
    hints = [f.hint for f in built.findings if f.code == "unknown-part"]
    assert hints == [
        'mark one of its terminals: "C2", 2 to 5, "C4", 7 to 10, "C1", 12 to 15, "C3", 17 to 20'
    ]


# A strip part whose bank marks its places 4 to 6 as 10 to 12, and a ZIPLink module whose own
# group marks its places 1 to 20 as 101 to 120.
PLACES = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import *

class BankPart(Strip):
    part = "BP-1"
    T = Terminals(3)
    P = Bank([10, 11, 12])

MAIN = Location("Main")
with MAIN:
    TB = {strip}
    TB.spare({spare})
"""
BANK_PART = 'BankPart("TB")'
OWN_LIST = 'ZL_RTB20("TB", T=Terminals(range(101, 121)))'


def spare_findings(tmp_path: Path, strip: str, spare: str) -> list[tuple[str, str, str]]:
    """Return the code, message and hint of each finding on the line of `TB.spare(spare)`."""
    _, built = build_all(tmp_path, PLACES.format(strip=strip, spare=spare))
    return [(f.code, f.message, f.hint) for f in built.findings if f.where.line == 13]


def test_a_number_in_spare_names_the_place_of_a_bank_terminal_on_a_strip_part(
    tmp_path: Path,
) -> None:
    # Place 4 is the bank terminal marked 10, the terminal that TB[4] names. A wire through
    # TB[4] wires it on both sides, so the mark is wrong.
    text = PLACES.format(strip=BANK_PART, spare="4") + (
        'P, N = Rail.supply("P", neutral="N", volts="24vdc")\n'
        'with Sheet("S"):\n'
        "    with power(P, ret=N):\n"
        '        with wire(TB[4]): load(Horn("H1"))\n'
    )
    _, built = build_all(tmp_path, text)
    assert [(f.code, f.problem) for f in built.findings if f.where.line == 13] == [
        ("spare-connected", "The rows wire TB[4] on both sides, so its .spare() mark is wrong.")
    ]


@pytest.mark.parametrize(
    ("strip", "spare", "code", "hint", "follow"),
    [
        (BANK_PART, "TB[4]", "pin-what", "write 4", "4"),
        (BANK_PART, "10", "unknown-part", "write 4", "4"),
        (BANK_PART, '"10"', "unknown-part", "write 4", "4"),
        (BANK_PART, '"P"', "pin-what", "mark one terminal of the bank: 4 to 6", "5"),
        (BANK_PART, "7", "unknown-part", "mark one of its terminals: 1 to 6", "6"),
        (BANK_PART, "TB[10]", "unknown-part", "write TB[4]", "TB[4]"),
        (OWN_LIST, "105", "unknown-part", "write 5", "5"),
        (OWN_LIST, "TB[105]", "unknown-part", "write TB[5]", "TB[5]"),
    ],
    ids=["bracket", "mark", "string", "bank", "past-end", "bank-bracket", "own", "own-bracket"],
)
def test_every_spare_hint_on_a_strip_part_builds_clean_when_followed(
    tmp_path: Path, strip: str, spare: str, code: str, hint: str, follow: str
) -> None:
    # A number names a place on a strip part, in brackets and in .spare() alike. So each hint
    # writes the place. Following each hint in turn, from *follow*, ends in a clean build.
    found = spare_findings(tmp_path, strip, spare)
    assert (found[0][0], found[0][2]) == (code, hint)
    for _ in range(2):
        found = spare_findings(tmp_path, strip, follow)
        if found:
            follow = found[0][2].removeprefix("write ")
    assert found == []


def test_a_missing_place_on_a_strip_part_is_named_as_a_place(tmp_path: Path) -> None:
    # Place 5 is marked 105, so "no terminal marked 105" would be false.
    assert spare_findings(tmp_path, OWN_LIST, "105") == [
        ("unknown-part", "TB has no place 105", "write 5")
    ]


NUMBERED = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import *
from ferrule.parts import Attach, Pin

class Card(Device):
    def define(self):
        names = tuple(str(n) for n in range(1, 21))
        parts = {f"p{n}": Pin(n) for n in names}
        parts.update(super().define())
        parts["io"] = Attach(*names, kind="click-20", plug=True, numbers=names)
        return parts

MAIN = Location("Main")
(P,) = Rail.supply("P")
with MAIN:
    D1 = Card("D1")
    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), D1])
with Sheet("S"):
    with power(P):
        feed(ZL1[2])
"""


def test_brackets_name_the_place_when_a_card_pin_is_a_number(tmp_path: Path) -> None:
    # The cable takes position 2 to terminal 12, so terminal 12 is marked 2. Brackets name the
    # place, so ZL1[2] names terminal 2, which position 7 reaches and which is marked 7.
    _, built = build_all(tmp_path, NUMBERED)
    strip = next(s for s in built.strips if s.tag == "ZL1")
    marks = [t.marking for t in strip.terminals]
    assert (marks[1], marks[11]) == ("7", "2")
    assert ("P", "ZL1:7") in ends(built)


H1 = '    LS2 = LimitSwitch("LS2")\n    H1 = Horn("H1")\n'
TIED_HINT = (
    "mounting ties each terminal of ZL1 to a pin of the device plugged into it, so name the "
    "terminal of the pin that the row goes to{}, or land the row on another strip"
)


@pytest.mark.parametrize(
    ("load", "hint"),
    [("sense(PLC1.x[2])", TIED_HINT.format(", ZL1.X2")), ("load(H1)", TIED_HINT.format(""))],
    ids=["to the card", "to a load"],
)
def test_a_row_that_names_a_whole_module_is_an_error(tmp_path: Path, load: str, hint: str) -> None:
    # Each terminal of the module carries a pin of the CPU. The cable ties ZL1.X2 to the input
    # X2, so a row to that input means ZL1.X2. No terminal of the module reaches the horn.
    text = zip_text(second="ZL1").replace("sense(PLC1.x[2])", load)
    text = text.replace('    LS2 = LimitSwitch("LS2")\n', H1)
    _, built = build_all(tmp_path, text)
    (error,) = [f for f in built.errors if f.code == "bare-strip"]
    assert (error.code, error.where.line, caret_text(error)) == ("bare-strip", 19, "ZL1")
    assert error.hint == hint


def test_a_module_with_terminals_of_its_own_lists_those(tmp_path: Path) -> None:
    # The group T2 adds two terminals that the cable does not reach.
    module = 'ZL_RTB20("ZL1", T=Terminals(20), T2=Terminals(2))'
    text = zip_text(module, "ZL1").replace("sense(PLC1.x[2])", "load(H1)")
    text = text.replace('    LS2 = LimitSwitch("LS2")\n', H1)
    _, built = build_all(tmp_path, text)
    (error,) = [f for f in built.errors if f.code == "bare-strip"]
    assert error.hint == "name a free terminal: ZL1[21], ZL1[22]"


# Three orders of the mounts and of a row that names terminal 14 by its place. Each joins the
# module to the card in the end, so each gives the card's labels and the same wires.
DECLARED = '    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), PLC1])\n'
ORDERS = {
    "card-then-module": (
        '    ZL1 = ZL_RTB20("ZL1")\n    CB = ZL_C0_CBL20()\n    PLC1.mount(CB)\n    ZL1.mount(CB)\n',
        "",
    ),
    "module-then-card": (
        '    ZL1 = ZL_RTB20("ZL1")\n    CB = ZL_C0_CBL20()\n    ZL1.mount(CB)\n    PLC1.mount(CB)\n',
        "",
    ),
    "card-after-the-row": (
        '    ZL1 = ZL_RTB20("ZL1")\n    CB = ZL_C0_CBL20()\n    ZL1.mount(CB)\n',
        "PLC1.mount(CB)\n",
    ),
}


@pytest.mark.parametrize("order", list(ORDERS))
def test_the_card_labels_come_with_whichever_mount_joins_the_module_to_the_card(
    tmp_path: Path, order: str
) -> None:
    declared, after = ORDERS[order]
    text = zip_text(second="ZL1[13]").replace(DECLARED, declared)
    text = text.replace(
        '    PLC1.pin("C1", N)\n',
        '    PLC1.pin("C1", N)\n    with power(P):\n        with wire(ZL1[14]): sense(PLC1.x[3])\n'
        + after,
    )
    text = text.replace('SPARE = ("X3", ', "SPARE = (")
    _, built = build_all(tmp_path, text)
    assert built.findings == []
    strip = next(s for s in built.strips if s.tag == "ZL1")
    assert [t.marking for t in strip.terminals] == LABELS
    assert {
        ("LS1:14", "ZL1:X1"),
        ("LS2:14", "ZL1:X2"),
        ("N", "ZL1:C1"),
        ("P", "ZL1:X3"),
    } <= ends(built)


def test_a_module_that_a_row_uses_before_its_mount_takes_the_labels_too(tmp_path: Path) -> None:
    # The row names terminal 14 by its place before the mount. The mount is still mount-late,
    # and the terminal takes the label X3 and keeps the wire.
    text = zip_text().replace(DECLARED, '    ZL1 = ZL_RTB20("ZL1")\n    CB = ZL_C0_CBL20()\n')
    text = text.replace(
        '    PLC1.pin("C1", N)\n',
        '    PLC1.pin("C1", N)\n    with power(P):\n        feed(ZL1[14])\nZL1.mount([CB, PLC1])\n',
    )
    _, built = build_all(tmp_path, text)
    assert "mount-late" in {f.code for f in built.findings}
    strip = next(s for s in built.strips if s.tag == "ZL1")
    assert [t.marking for t in strip.terminals] == LABELS
    assert ("P", "ZL1:X3") in ends(built)


def test_a_label_named_before_the_card_is_mounted_is_unknown(tmp_path: Path) -> None:
    text = zip_text(second="ZL1.X2").replace(
        DECLARED, '    ZL1 = ZL_RTB20("ZL1")\n    CB = ZL_C0_CBL20()\n    ZL1.mount(CB)\n'
    )
    text = text.replace('    PLC1.pin("C1", N)\n', '    PLC1.pin("C1", N)\nPLC1.mount(CB)\n')
    found = refused(build_all(tmp_path, text))
    assert [(found.code, found.message, found.hint)] == [
        (
            "unknown-part",
            "ZL1 has no ZL1.X2",
            "mount the cable and its card on ZL1 before this row, so that its terminals take "
            "the card's labels, or name the terminal by its place, ZL1[1] to ZL1[20]",
        )
    ]


def test_brackets_do_not_name_a_card_label(tmp_path: Path) -> None:
    found = refused(build_all(tmp_path, zip_text(second='ZL1["X2"]')))
    assert (found.code, found.hint) == ("unknown-part", "write ZL1.X2")


def test_a_numbered_label_that_clashes_with_a_kept_number_is_a_finding(tmp_path: Path) -> None:
    # With position 11 empty, terminal 16 keeps "16", and position 16 marks terminal 6 "16" too.
    # The strip keeps its numbers, and ZL1[2] still names place 2.
    text = NUMBERED.replace("range(1, 21))", "range(1, 21) if n != 11)")
    _, built = build_all(tmp_path, text)
    found = [(f.code, f.message) for f in built.findings if f.code == "strip-item"]
    assert found == [("strip-item", "the card's labels and the strip's numbers both mark 16")]
    strip = next(s for s in built.strips if s.tag == "ZL1")
    assert [t.marking for t in strip.terminals] == [str(n) for n in range(1, 21)]
    assert ("P", "ZL1:2") in ends(built)


def test_a_ziplink_cable_with_no_card_is_one_finding(tmp_path: Path) -> None:
    # A row can't name the cable's pins, so they are no unconnected-pin findings.
    text = NUMBERED.replace(
        'ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), D1])',
        'ZL1 = ZL_RTB20("ZL1").mount(ZL_C0_CBL20())',
    )
    text = text.replace('    D1 = Card("D1")\n', "")
    _, built = build_all(tmp_path, text)
    line = text.splitlines().index('    ZL1 = ZL_RTB20("ZL1").mount(ZL_C0_CBL20())') + 1
    found = [
        (f.code, f.where.line, f.message, f.hint) for f in built.findings if f.level == "error"
    ]
    assert found == [
        (
            "cable-open",
            line,
            "ZL1's ZL_C0_CBL20 has nothing mounted on its card end",
            "mount the device for its card end with .mount(), or remove the cable. Until both "
            "ends are mounted, the build doesn't check the pins that the cable joins, such as a "
            "card's unwired pins",
        )
    ]


EXT_OPEN = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
class M12Ext(Extension, connector=M12_4): pass
with MAIN:
    PX1 = Sensor("PX1", connector=M12_4).mount(M12Ext())
    R1 = ControlRelay("R1").spare("contact")
with Sheet("S"):
    with power(P, ret=N):
        with wire(PX1): load(R1)
"""


def test_an_extension_with_no_cordset_is_cordset_missing_alone(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, EXT_OPEN)
    assert [f.code for f in built.findings] == ["cordset-missing"]


CORD_OPEN = """\
from ferrule import *
from ferrule.hardware.generic import *
class M12Cord(Cordset, connector=M12_4): pass
class M12Ext(Extension, connector=M12_4): pass
MACH = Location("Machine")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with MACH:
    E1 = M12Ext("E1").mount(M12Cord())
"""


def test_an_extension_on_a_cordset_with_no_sensor_is_open_and_its_leads_unconnected(
    tmp_path: Path,
) -> None:
    # The open end is one finding. The leads are screws that a row can wire, so each is reported.
    _, built = build_all(tmp_path, CORD_OPEN)
    found = sorted((f.code, f.where.line, f.message) for f in built.findings)
    assert found == [
        ("cable-open", 8, "E1 has nothing mounted on its sensor end"),
        ("unconnected-pin", 8, "E1:BK is unconnected"),
        ("unconnected-pin", 8, "E1:BN is unconnected"),
        ("unconnected-pin", 8, "E1:BU is unconnected"),
        ("unconnected-pin", 8, "E1:WH is unconnected"),
    ]


def test_a_lead_after_a_dot_names_its_cordset_and_how_to_name_a_screw(tmp_path: Path) -> None:
    text = (
        CORD_OPEN
        + 'with Sheet("S"):\n    with power(P, ret=N):\n        with wire(E1.BK): load(N)\n'
    )
    found = refused(build_all(tmp_path, text))
    assert (found.code, found.message, found.hint) == (
        "unknown-part",
        "M12Ext has no part 'BK'",
        'BK is a screw of E1\'s M12Cord, not a part: write E1["BK"] in power() or ret=, or '
        'declare E1.pin("BK", point)',
    )


# ── A strip that a class makes a plug ────────────────────────────────────

PLUGGED_STRIP = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Pin

class Lead(PremadeCable):
    part = "LEAD"
    BN, BU = Pin("BN"), Pin("BU")
    box = Attach("BN", "BU", kind="home")

class Box(Strip):
    part = "BOX"
    T = Terminals(2)
    home = Attach(kind="home", plug=True)

P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    CR1 = ControlRelay("CR1").spare("13", "14")
    B1 = Box("B1").mount(Lead("W1"))
with Sheet("S"):
    with power(P, ret=N):
        with wire(B1[1]): load(CR1)
    with power(P, ret=N): feed(B1[2])
"""


# The cable of PLUGGED_STRIP with its face as the plug, which is the side that a cable has.
CABLE_PLUG = PLUGGED_STRIP.replace('"BU", kind="home")', '"BU", kind="home", plug=True)')
# The lead of the cable is the only conductor at each terminal, so the wires that the rows land
# on B1[1] and B1[2] land on its leads BN and BU (#206).
LANDED = {("P", "W1:BN"), ("W1:BN", "CR1:A1"), ("P", "W1:BU")}


@pytest.mark.parametrize("mount", ['Lead("W1")', 'home=Lead("W1")'])
def test_a_plug_face_on_a_strip_is_one_error(tmp_path: Path, mount: str) -> None:
    _, built = build_all(tmp_path, CABLE_PLUG.replace('.mount(Lead("W1"))', f".mount({mount})"))
    (found,) = [f for f in built.findings if f.level == "error"]
    assert found.code == "strip-item"
    assert found.message == "Box.home has plug=True, and a face of a strip is a socket"
    assert found.hint == (
        "leave out plug=True on home. The face of the cable that goes into it has plug=True"
    )
    # The rows still land on the leads of the cable under the terminals that they name.
    assert ends(built) >= LANDED


def test_the_fix_for_a_plug_face_on_a_strip_builds(tmp_path: Path) -> None:
    _, built = build_all(
        tmp_path, CABLE_PLUG.replace('Attach(kind="home", plug=True)', 'Attach(kind="home")')
    )
    assert [f.code for f in built.findings if f.level == "error"] == []
    assert ends(built) >= LANDED


@pytest.mark.parametrize(
    ("face", "problem"),
    [
        ('"1", "2", kind="home", numbers=5', "numbers=5 is not a list of numbers"),
        ('"1", "2", kind="home", numbers=("1", "1")', "1 stands twice or more"),
        # A face that lists no terminals numbers each terminal by its place.
        ('kind="home", numbers=("1", "2")', "the face has 0 pins and 2 numbers"),
    ],
)
def test_wrong_numbers_on_a_strip_are_one_error(tmp_path: Path, face: str, problem: str) -> None:
    text = CABLE_PLUG.replace('Attach(kind="home", plug=True)', f"Attach({face})")
    _, built = build_all(tmp_path, text)
    errors = [f for f in built.findings if f.level == "error"]
    assert [(f.code, f.message) for f in errors] == [("attach-numbers", problem)]


def test_a_cable_with_no_plug_on_that_strip_is_told_to_have_one(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, PLUGGED_STRIP)
    errors = [f for f in built.findings if f.level == "error"]
    assert [f.code for f in errors] == ["strip-item", "mount-misfit"]
    assert "with plug=True" in errors[1].hint


# ── A strip part with a bank of its own, such as an M12 field box ───────

FIELD_BOX = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Pin

class Prox(Sensor):
    part = "PROX"
    cord = Attach("BN", "BU", "BK", kind="m12", plug=True, numbers=["1", "3", "4"])

class Box2(Strip):
    part, maker = "BOX-2", "Generic"
    P = Bank(["1.1", "2.1"])
    N = Bank(["1.3", "2.3"])
    S = Terminals(["1.4", "2.4"])
    port1 = Attach("1.1", "1.3", "1.4", kind="m12", numbers=["1", "3", "4"])
    port2 = Attach("2.1", "2.3", "2.4", kind="m12", numbers=["1", "3", "4"])

P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    TB1 = Strip("TB1", T=Terminals(4, wires=6))
    CR1 = ControlRelay("CR1").spare("13", "14")
    CR2 = ControlRelay("CR2").spare("13", "14")
with Location("Machine"):
    PX1, PX2 = Prox("PX1"), Prox("PX2")
    BOX1 = Box2("BOX1").mount(port1=PX1, port2=PX2)
with Sheet("S"):
    with power(P, N): feed((TB1[1], TB1[2]))
    with power(TB1[1], ret=TB1[2]):
        with wire(PX1, TB1[3]): load(CR1)
        with wire(PX2, TB1[4]): load(CR2)
"""


def test_a_plug_lands_on_a_terminal_of_a_bank_that_the_part_class_states(tmp_path: Path) -> None:
    # The sensors' supply leads land on the terminals of the box's banks. Each lead is one
    # wire from the panel. Neither the build nor the pages have a finding.
    _, built = build_all(tmp_path, FIELD_BOX)
    assert [(f.code, f.message) for f in built.findings] == []
    assert [(f.code, f.message) for f in package(built, STYLE).findings] == []
    assert {
        ("TB1:1", "BOX1:1.1"),
        ("TB1:1", "BOX1:2.1"),
        ("TB1:2", "BOX1:1.3"),
        ("TB1:2", "BOX1:2.3"),
        ("BOX1:1.4", "TB1:3"),
        ("BOX1:2.4", "TB1:4"),
    } <= ends(built)


def test_a_face_that_names_a_terminal_the_strip_lacks_is_one_finding_at_the_face(
    tmp_path: Path,
) -> None:
    text = FIELD_BOX.replace('Attach("2.1", "2.3"', 'Attach("2.1", "2.9"')
    _, built = build_all(tmp_path, text)
    message = "the face port2 of Box2 names 2.9, and Box2 has no terminal marked 2.9"
    assert [(f.code, f.message) for f in built.findings] == [("strip-item", message)]
    assert caret_text(built.findings[0]) == "port2"


def test_a_wrong_bank_marking_under_a_face_is_one_finding(tmp_path: Path) -> None:
    # The face lists 2.3, which no terminal has now. The marking's own finding says why.
    text = FIELD_BOX.replace('Bank(["1.3", "2.3"])', 'Bank(["1.3", "1.1"])')
    _, built = build_all(tmp_path, text)
    found = [(f.code, f.message) for f in built.findings]
    assert found == [("strip-item", "two terminals are marked 1.1")]


def test_a_bank_that_the_drawing_writes_on_a_box_is_its_finding_only(tmp_path: Path) -> None:
    # The faces still meet the terminals, so the plugs land and nothing else is reported.
    groups = 'P=Bank(["1.1", "2.1"]), N=Bank(["1.3", "2.3"]), S=Terminals(["1.4", "2.4"])'
    text = FIELD_BOX.replace('Box2("BOX1")', f'Box2("BOX1", {groups})')
    _, built = build_all(tmp_path, text)
    lead = "Box2 takes a plug on each terminal, and the groups put terminals"
    assert [(f.code, f.message) for f in built.findings] == [
        ("strip-item", f"{lead} 1, 2 in bank P"),
        ("strip-item", f"{lead} 3, 4 in bank N"),
    ]
    assert ("TB1:1", "BOX1:1.1") in ends(built)
