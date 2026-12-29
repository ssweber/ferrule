"""An M12 field box: sensors plug into its ports, and a home run carries their leads to the panel.

The drawing is the notation of issue #206. The box is a strip part with a
bank for 24 V, a bank for 0 V and a terminal for each signal. Its face
`home` takes a home-run cordset, whose leads are loose at the panel end.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from refused import class_mistake
from test_build import build_all, caret_text
from test_grid import ladders
from test_shapes import _record, check_grid
from test_strips import wires
from test_tagged_cords import check_clean, texts
from ways import WAYS

import ferrule
from ferrule.built import BuiltProject
from ferrule.fieldlist import field_list
from ferrule.grid.cells import Port
from ferrule.grid.mismatch import mismatches
from ferrule.grid.page import package
from ferrule.grid.sheet import composed
from ferrule.ids import TerminalId
from ferrule.parts import Attach
from ferrule.strips import Strip
from ferrule.style import PRESETS, Style
from ferrule.terminallist import terminal_list
from ferrule.wirelist import wire_list

FIELD_BOX = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Pin

class Prox18(Sensor, connector=M12_4):
    part = "PROX18"

class HomeRun(PremadeCable):
    part = "HOMERUN"
    BN, BU, WH, GN, YE, GY = (Pin(c, wires=1) for c in ("BN", "BU", "WH", "GN", "YE", "GY"))
    box = Attach("BN", "BU", "WH", "GN", "YE", "GY", kind="box4-home", plug=True,
                 numbers=["P", "N", "1.4", "2.4", "3.4", "4.4"])

class Box4(Strip, connector=M12_4):
    part, maker = "BOX-4", "Generic"
    P = Bank(["1.1", "2.1", "3.1", "4.1"])
    N = Bank(["1.3", "2.3", "3.3", "4.3"])
    S = Terminals(["1.4", "2.4", "3.4", "4.4"])
    home = Attach("P", "N", "1.4", "2.4", "3.4", "4.4", kind="box4-home",
                  numbers=["P", "N", "1.4", "2.4", "3.4", "4.4"])
    port1 = Attach("1.1", "1.3", "1.4", kind="connector", numbers=["1", "3", "4"])
    port2 = Attach("2.1", "2.3", "2.4", kind="connector", numbers=["1", "3", "4"])
    port3 = Attach("3.1", "3.3", "3.4", kind="connector", numbers=["1", "3", "4"])
    port4 = Attach("4.1", "4.3", "4.4", kind="connector", numbers=["1", "3", "4"])

PANEL, FIELD = Location("Panel"), Location("Machine")
P, N = Rail.supply("24V", neutral="0V", volts="24vdc")
PE = Rail.earth("PE")
with PANEL:
    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE).pin("C1", N)
    PLC1.spare("ETH", "24vdc", "0V", "X5", "X6", "X7", "X8", "V1", "Y1", "Y2", "Y3", "Y4")
    PLC1.spare("V2", "Y5", "Y6", "C0", "C2")
    TB1 = Strip("TB1", T=Terminals(8))
with FIELD:
    PX1, PX2, PX3, PX4 = (Prox18(f"PX{n}", "Part at station") for n in range(1, 5))
    BOX1 = Box4("BOX1").mount(HomeRun(), port1=PX1, port2=PX2, port3=PX3, port4=PX4)
with Sheet("Infeed sensors"):
    with power(P, N): feed((TB1[1], TB1[2]))
    with power(TB1[1], ret=TB1[2]):
        with wire(PX1, TB1[3]): sense(PLC1.x[1])
        with wire(PX2, TB1[4]): sense(PLC1.x[2])
        with wire(PX3, TB1[5]): sense(PLC1.x[3])
        with wire(PX4, TB1[6]): sense(PLC1.x[4])
"""
# The box with two sensors, on its first two ports.
TWO = (
    FIELD_BOX.replace(", port3=PX3, port4=PX4)", ")")
    .replace("PX1, PX2, PX3, PX4 = (", "PX1, PX2 = (")
    .replace("range(1, 5))", "range(1, 3))")
    .replace("        with wire(PX3, TB1[5]): sense(PLC1.x[3])\n", "")
    .replace("        with wire(PX4, TB1[6]): sense(PLC1.x[4])\n", "")
    .replace('"0V", "X5"', '"0V", "X3", "X4", "X5"')
)
# The wires of the home run: one for each lead, and none from a sensor.
HOME_RUN = {
    ("TB1:1", "BOX1:BN"),
    ("TB1:2", "BOX1:BU"),
    ("BOX1:WH", "TB1:3"),
    ("BOX1:GN", "TB1:4"),
    ("BOX1:YE", "TB1:5"),
    ("BOX1:GY", "TB1:6"),
}
# A box with two signals per port: pin 4 and pin 2 of each port have a core of the home run.
SPOTS = '("P", "N", "1.4", "1.2", "2.4", "2.2", "3.4", "3.2", "4.4", "4.2")'
DOUBLE = f"""\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Pin

class Prox18(Sensor, connector=M12_4):
    part = "PROX18"

class Prox4(Sensor, connector=M12_4, contacts="NO NC"):
    part = "PROX4"

LEADS = ("BN", "BU", "C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8")
SPOTS = {SPOTS}

class HomeRun(PremadeCable):
    part = "HOMERUN-8"
    BN, BU, C1, C2, C3, C4, C5, C6, C7, C8 = (Pin(c, wires=1) for c in LEADS)
    box = Attach(*LEADS, kind="box4-home", plug=True, numbers=list(SPOTS))

class Box4(Strip, connector=M12_4):
    part, maker = "BOX-4-2", "Generic"
    P = Bank(["1.1", "2.1", "3.1", "4.1"])
    N = Bank(["1.3", "2.3", "3.3", "4.3"])
    S = Terminals(["1.4", "1.2", "2.4", "2.2", "3.4", "3.2", "4.4", "4.2"])
    home = Attach(*SPOTS, kind="box4-home", numbers=list(SPOTS))
    port1 = Attach("1.1", "1.2", "1.3", "1.4", kind="connector", numbers=["1", "2", "3", "4"])
    port2 = Attach("2.1", "2.2", "2.3", "2.4", kind="connector", numbers=["1", "2", "3", "4"])
    port3 = Attach("3.1", "3.2", "3.3", "3.4", kind="connector", numbers=["1", "2", "3", "4"])
    port4 = Attach("4.1", "4.2", "4.3", "4.4", kind="connector", numbers=["1", "2", "3", "4"])

PANEL, FIELD = Location("Panel"), Location("Machine")
P, N = Rail.supply("24V", neutral="0V", volts="24vdc")
PE = Rail.earth("PE")
with PANEL:
    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE).pin("C1", N)
    PLC1.spare("ETH", "24vdc", "0V", "X4", "X5", "X6", "X7", "X8", "V1", "Y1", "Y2", "Y3", "Y4")
    PLC1.spare("V2", "Y5", "Y6", "C0", "C2")
    TB1 = Strip("TB1", T=Terminals(8))
with FIELD:
    PX1 = Prox4("PX1", "Part at station")
    PX2 = Prox18("PX2", "Part at station")
    BOX1 = Box4("BOX1").mount(HomeRun(), port1=PX1, port2=PX2)
with Sheet("Infeed sensors"):
    with power(P, N): feed((TB1[1], TB1[2]))
    with power(TB1[1], ret=TB1[2]):
        with wire(PX1, TB1[3]): sense(PLC1.x[1])
        with wire(PX1.contact[2].nc, TB1[4]): sense(PLC1.x[2])
        with wire(PX2, TB1[5]): sense(PLC1.x[3])
"""


def ends(built: BuiltProject) -> set[tuple[str, str]]:
    """Return the two ends of each wire of *built* that has two."""
    return {(a, b) for a, b, *_ in wires(built) if a and b}


def box_ends(built: BuiltProject) -> set[tuple[str, str]]:
    """Return the ends of each wire of *built* that reaches BOX1."""
    return {(a, b) for a, b in ends(built) if "BOX1" in a or "BOX1" in b}


def findings(built: BuiltProject) -> list[tuple[str, str]]:
    """Return the code and the message of each finding of *built* that is no info."""
    return [(f.code, f.message) for f in built.findings if f.level != "info"]


def line_of(text: str, part: str) -> int:
    """Return the number of the first line of *text* that holds *part*."""
    return next(n for n, line in enumerate(text.splitlines(), 1) if part in line)


def test_each_lead_of_the_home_run_is_one_wire_and_the_pages_check_clean(tmp_path: Path) -> None:
    # Four sensors share the BN lead. So the build has one wire for it, and each row draws it.
    _, built = build_all(tmp_path, FIELD_BOX)
    assert findings(built) == []
    assert box_ends(built) == HOME_RUN
    check_clean(built)


def test_a_lead_with_no_sensor_on_its_pin_is_spare(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, TWO)
    assert findings(built) == []
    assert box_ends(built) == HOME_RUN - {("BOX1:YE", "TB1:5"), ("BOX1:GY", "TB1:6")}
    assert {"BOX1:YE", "BOX1:GY"} <= {str(pin) for pin in built.spares}
    check_clean(built)


def test_the_terminal_list_leaves_a_terminal_under_a_plug_unmarked(tmp_path: Path) -> None:
    # The terminals of port 3 and port 4 have no plug, so they are spare.
    _, built = build_all(tmp_path, TWO)
    far = {row[2]: row[4] for row in terminal_list(built) if row[0] == "BOX1"}
    assert {far[m] for m in ("1.1", "2.1", "1.3", "2.3", "1.4", "2.4")} == {""}
    assert {far[m] for m in ("3.1", "4.1", "3.3", "4.3", "3.4", "4.4")} == {"spare"}


def test_a_box_with_its_cable_molded_on_has_the_same_wires(tmp_path: Path) -> None:
    # The box is a FieldBox, whose ports share its BN and BU cores.
    _, built = build_all(tmp_path, molded(FIELD_BOX))
    assert findings(built) == []
    assert box_ends(built) == HOME_RUN
    check_clean(built)


def test_only_a_pre_made_cable_carries_a_wire_through_its_plug(tmp_path: Path) -> None:
    # A plain device in the home face is no cable, so each wire lands on the box's terminal.
    text = FIELD_BOX.replace("class HomeRun(PremadeCable):", "class HomeRun(Device):")
    text = text.replace(
        "from ferrule.parts", "from ferrule.device import Device\nfrom ferrule.parts"
    )
    _, built = build_all(tmp_path, text)
    assert {("TB1:1", f"BOX1:{n}.1") for n in range(1, 5)} <= ends(built)
    assert ("BOX1:1.4", "TB1:3") in ends(built)
    assert not any("BOX1:BN" in pair for pair in ends(built))


def test_a_home_run_on_a_terminal_of_the_bank_lands_the_same_wires(tmp_path: Path) -> None:
    # The face meets 2.1 and 4.3, terminals of the banks, and not the bars.
    text = FIELD_BOX.replace('    home = Attach("P", "N",', '    home = Attach("2.1", "4.3",')
    _, built = build_all(tmp_path, text)
    assert findings(built) == []
    assert box_ends(built) == HOME_RUN
    check_clean(built)


def test_two_home_runs_on_one_bank_are_one_finding(tmp_path: Path) -> None:
    second = (
        '    home2 = Attach("P", "N", "1.4", "2.4", "3.4", "4.4", kind="box4-home",\n'
        '                   numbers=["P", "N", "1.4", "2.4", "3.4", "4.4"])\n'
    )
    text = FIELD_BOX.replace("    home = Attach(", second + "    home = Attach(")
    text = text.replace(".mount(HomeRun(), ", '.mount(HomeRun("CBL1"), HomeRun("CBL2"), ')
    _, built = build_all(tmp_path, text)
    # The wires stay apart, and terminal-full counts the wires to one place of the box as one.
    (found,) = [f for f in built.findings if f.level != "info"]
    assert found.code == "cable-crowded"
    assert found.message == (
        "CBL1 and CBL2 both have a lead at 6 places of BOX1, such as CBL1:BN and CBL2:BN"
    )
    assert caret_text(found) == 'HomeRun("CBL2")'
    assert found.hint.startswith("plug one cable into each terminal or bank of BOX1")


NUMBERS = '["P", "N", "1.4", "2.4", "3.4", "4.4"]'
WRONG_NUMBERS = {
    "one twice": ('["P", "N", "1.4", "2.4", "3.4", "3.4"]', "3.4 stands twice or more"),
    "two twice": ('["P", "P", "1.4", "2.4", "3.4", "3.4"]', "P and 3.4 stand twice or more"),
    "one too few": ('["P", "N", "1.4", "2.4", "3.4"]', "the face has 6 pins and 5 numbers"),
    "one too many": (
        '["P", "N", "1.4", "2.4", "3.4", "4.4", "5"]',
        "the face has 6 pins and 7 numbers",
    ),
}


@pytest.mark.parametrize("face", ["home run", "box"])
@pytest.mark.parametrize("wrong", WRONG_NUMBERS)
def test_a_wrong_list_of_numbers_is_one_finding(tmp_path: Path, wrong: str, face: str) -> None:
    given, problem = WRONG_NUMBERS[wrong]
    before, after = FIELD_BOX.split("class Box4")
    if face == "home run":
        before = before.replace(f"numbers={NUMBERS}", f"numbers={given}")
    else:
        after = after.replace(f"numbers={NUMBERS}", f"numbers={given}", 1)
    text = f"{before}class Box4{after}"
    _, built = build_all(tmp_path, text)
    (found,) = [f for f in built.findings if f.level != "info"]
    assert (found.code, found.level, found.message) == ("attach-numbers", "error", problem)
    assert caret_text(found) == f"numbers={given}"
    pins = "BN BU WH GN YE GY" if face == "home run" else "P N 1.4 2.4 3.4 4.4"
    listed = ", ".join(f'"{pin}"' for pin in pins.split())
    assert found.hint == (
        f"write one number for each pin of Attach({listed}, ...), and each number once"
    )


def test_a_wrong_list_of_numbers_outside_a_drawing_is_kept_as_a_fact() -> None:
    face = Attach("1", "2", kind="relay", numbers=("13", "13"))
    assert not face.misnumbered
    wrong = face.resolved([("1",), ("2",)]).wrong
    assert wrong is not None
    assert wrong.message == "13 stands twice or more"


def parallel(text: str) -> str:
    """Return *text* with a 7th lead BU2 on the home run, which goes into 4.3 of the bank N."""
    text = text.replace(
        '"BN", "BU", "WH", "GN", "YE", "GY", kind="box4-home", plug=True,',
        '"BN", "BU", "WH", "GN", "YE", "GY", "BU2", kind="box4-home", plug=True,',
    )
    text = text.replace(
        'numbers=["P", "N", "1.4", "2.4", "3.4", "4.4"])\n\nclass Box4',
        'numbers=["P", "N", "1.4", "2.4", "3.4", "4.4", "4.3"])\n    BU2 = Pin("BU2", wires=1)\n'
        "\nclass Box4",
    )
    # The 7th lead goes into 4.3, a terminal of the bank N, so BU and BU2 are both at N.
    return text.replace(
        '    home = Attach("P", "N", "1.4", "2.4", "3.4", "4.4", kind="box4-home",\n'
        '                  numbers=["P", "N", "1.4", "2.4", "3.4", "4.4"])',
        '    home = Attach("P", "N", "1.4", "2.4", "3.4", "4.4", "4.3", kind="box4-home",\n'
        '                  numbers=["P", "N", "1.4", "2.4", "3.4", "4.4", "4.3"])',
    )


def test_two_leads_of_one_cable_at_one_place_are_parallel(tmp_path: Path) -> None:
    # The wire to N lands on BU, the first of the two in the cable's pins, and BU2 is spare.
    _, built = build_all(tmp_path, parallel(FIELD_BOX))
    assert findings(built) == []
    assert box_ends(built) == HOME_RUN
    assert "BOX1:BU2" in {str(pin) for pin in built.spares}
    # PX4's BU sits on 4.3 beside BU2, so the terminal is no spare.
    far = {row[2]: row[4] for row in terminal_list(built) if row[0] == "BOX1"}
    assert far["4.3"] == ""
    check_clean(built)


def test_a_spare_under_a_plug_whose_lead_is_wired_is_spare_connected(tmp_path: Path) -> None:
    text = FIELD_BOX.replace('Box4("BOX1").mount(', 'Box4("BOX1").spare("3.4").mount(')
    _, built = build_all(tmp_path, text)
    (found,) = [f for f in built.findings if f.level == "error"]
    assert found.code == "spare-connected"
    assert found.message == (
        'PX3 plugs into BOX1["3.4"] and carries a wire, so its .spare() mark is wrong.'
    )
    assert found.hint == 'remove "3.4" from .spare(), or plug PX3 into another port'
    lines = [line_of(text, '.spare("3.4")'), line_of(text, "wire(PX3, TB1[5])")]
    assert [frame.where.line for frame in found.frames] == lines


def test_a_spare_under_a_stack_of_plugs_is_spare_connected(tmp_path: Path) -> None:
    # PX1 plugs into an extension, and the extension into port 1.
    extension = 'class M12Ext(Extension, connector=M12_4):\n    part = "EXT12"\n\nclass HomeRun'
    text = FIELD_BOX.replace("class HomeRun", extension, 1)
    text = text.replace("port1=PX1", "port1=[M12Ext(), PX1]")
    text = text.replace('Box4("BOX1").mount(', 'Box4("BOX1").spare("1.4").mount(')
    _, built = build_all(tmp_path, text)
    (found,) = [f for f in built.findings if f.code == "spare-connected"]
    assert found.message.startswith('PX1 plugs into BOX1["1.4"]')


# Rows that name a place of the box itself, while a home run is mounted (#206 review).
BOX_BANKS = FIELD_BOX.replace(
    "    with power(P, N): feed((TB1[1], TB1[2]))\n    with power(TB1[1], ret=TB1[2]):\n",
    "    with power(P, N): feed((BOX1.P, BOX1.N))\n    with power(BOX1.P, ret=BOX1.N):\n",
).replace('TB1 = Strip("TB1", T=Terminals(8))', 'TB1 = Strip("TB1", T=Terminals(8)).spare(1, 2)')


def test_a_row_on_a_bank_of_the_box_lands_on_the_lead_there(tmp_path: Path) -> None:
    # The lead is the only conductor at the bank, so the feeds land on BN and BU.
    _, built = build_all(tmp_path, BOX_BANKS)
    assert findings(built) == []
    assert {("24V", "BOX1:BN"), ("0V", "BOX1:BU")} <= ends(built)
    assert not any(".1" in a or ".3" in a or ".1" in b or ".3" in b for a, b in box_ends(built))
    check_clean(built)


def test_a_row_on_a_free_terminal_of_the_box_lands_on_the_lead_there(tmp_path: Path) -> None:
    text = TWO.replace('"0V", "X3", "X4", "X5"', '"0V", "X4", "X5"')
    text += '    with power(BOX1["3.4"]): feed(TB1[5])\n    with power(TB1[5]): sense(PLC1.x[3])\n'
    _, built = build_all(tmp_path, text)
    assert ("BOX1:YE", "TB1:5") in ends(built)
    assert "BOX1:YE" not in {str(pin) for pin in built.spares}
    assert not any("BOX1:3.4" in pair for pair in ends(built))


def test_a_row_on_a_terminal_under_a_plug_is_a_second_wire_on_its_lead(tmp_path: Path) -> None:
    # PX1 sits on 1.4, so a row that names 1.4 puts a second wire on WH.
    text = TWO.replace('"0V", "X3", "X4", "X5"', '"0V", "X4", "X5"')
    text += '    with power(BOX1["1.4"]): sense(PLC1.x[3])\n'
    _, built = build_all(tmp_path, text)
    assert ("BOX1:WH", "PLC1:X3") in ends(built)
    assert ("screw-full", "BOX1:WH has 2 wires, and the screw accepts 1.") in findings(built)


def test_a_face_that_lists_a_terminal_twice_is_one_finding(tmp_path: Path) -> None:
    text = FIELD_BOX.replace('Attach("2.1", "2.3", "2.4"', 'Attach("2.1", "2.1", "2.4"')
    _, built = build_all(tmp_path, text)
    assert findings(built) == [("strip-item", "the face port2 of Box4 lists 2.1 twice")]
    assert built.findings[0].frames[0].where.line == line_of(text, "    port2 = ")


def test_a_sensor_mounted_by_place_into_a_lost_face_adds_no_finding(tmp_path: Path) -> None:
    text = FIELD_BOX.replace('Attach("2.1", "2.3", "2.4"', 'Attach("2.1", "2.3", "2.9"')
    text = text.replace(
        ".mount(HomeRun(), port1=PX1, port2=PX2,", ".mount(HomeRun(), PX2, port1=PX1,"
    )
    _, built = build_all(tmp_path, text)
    message = "the face port2 of Box4 names 2.9, and Box4 has no terminal marked 2.9"
    assert findings(built) == [("strip-item", message)]


def test_a_box_names_its_connector_on_its_class_line(tmp_path: Path) -> None:
    text = FIELD_BOX.replace(
        "class Box4(Strip, connector=M12_4):", "class Box4(Strip, connector=M8_3):"
    )
    _, built = build_all(tmp_path, text)
    assert {f.code for f in built.findings if f.level == "error"} == {"connector-mismatch"}


def test_a_connector_with_a_wrong_table_is_one_finding_and_the_box_is_left_out(
    tmp_path: Path,
) -> None:
    wrong = 'M9 = Connector("M9", {1: "BN", 3: "BN"})\nclass Box4(Strip, connector=M9):'
    text = FIELD_BOX.replace("class Box4(Strip, connector=M12_4):", wrong)
    text = text.replace("import Attach, Pin", "import Attach, Connector, Pin")
    built = ferrule.build(ferrule.record(tmp_path / "panel.py", source=text))
    assert "two pins have one color: 1 and 3 are BN" in class_mistake(built)
    # The build leaves the box out, as it leaves out a sensor with such a connector.
    assert "BOX1" not in [strip.tag for strip in built.strips]
    assert [f.code for f in built.findings] == ["part-class"]


def test_a_left_out_home_run_adds_no_finding_about_a_cordset_or_a_full_terminal(
    tmp_path: Path,
) -> None:
    text = FIELD_BOX.replace('    part = "HOMERUN"', "    part = 5")
    _, built = build_all(tmp_path, text)
    assert [f.code for f in built.findings] == ["part-class"]
    assert "5 is not text" in class_mistake(built)


def test_a_connector_in_quotes_raises_outside_a_recording() -> None:
    with pytest.raises(TypeError, match="Box4\\(connector=...\\): 'M12_4' is not a connector"):

        class Box4(Strip, connector="M12_4"):  # ty: ignore[invalid-argument-type]
            pass


def test_each_output_of_a_four_wire_sensor_has_its_own_core(tmp_path: Path) -> None:
    # PX1's NO (BK, pin 4) lands on C1 and its NC (WH, pin 2) on C2. PX2 has 3 wires, so the
    # core C4 under its pin 2 is spare, and so are the cores of the empty ports.
    _, built = build_all(tmp_path, DOUBLE)
    assert findings(built) == []
    assert {
        ("BOX1:C1", "TB1:3"),
        ("BOX1:C2", "TB1:4"),
        ("BOX1:C3", "TB1:5"),
        ("TB1:1", "BOX1:BN"),
        ("TB1:2", "BOX1:BU"),
    } == box_ends(built)
    assert {f"BOX1:C{n}" for n in range(4, 9)} <= {str(pin) for pin in built.spares}
    far = {row[2]: row[4] for row in terminal_list(built) if row[0] == "BOX1"}
    assert far["2.2"] == "spare"
    check_clean(built)


def test_a_four_wire_sensor_on_a_port_with_one_signal_is_told_the_port_lacks_its_pin(
    tmp_path: Path,
) -> None:
    text = FIELD_BOX.replace(
        "class HomeRun",
        'class Prox4(Sensor, connector=M12_4, contacts="NO NC"):\n    part = "PROX4"\n\nclass HomeRun',
    )
    text = text.replace("    BOX1 = ", '    PX1 = Prox4("PX1", "Part at station")\n    BOX1 = ')
    text = text.replace("PX1, PX2, PX3, PX4 = (", "PX2, PX3, PX4 = (").replace(
        "range(1, 5)", "range(2, 5)"
    )
    text = (
        text.replace('"0V", "X5"', '"0V"')
        + "        with wire(PX1.contact[2].nc, TB1[7]): sense(PLC1.x[5])\n"
    )
    _, built = build_all(tmp_path, text)
    (found,) = [f for f in built.findings if f.level == "error"]
    assert found.code == "cordset-pin"
    assert found.message == "PX1:WH needs pin 2, and its port on BOX1 has none"
    assert found.hint.startswith("plug PX1 into a port that carries pin 2")
    assert found.frames[0].where.line == line_of(text, "wire(PX1.contact[2].nc")


# A cable with a plug at each end, between a card's socket and a module's socket (#206 review).
PATCH = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Pin

class Card(Device):
    part = "CARD4"
    A1, A2, A3, A4 = (Pin(n) for n in ("A1", "A2", "A3", "A4"))
    edge = Attach("A1", "A2", "A3", "A4", kind="edge4", numbers=["1", "2", "3", "4"])

class Patch(PremadeCable):
    part = "PATCH4"
    C1, C2, C3, C4 = (Pin(n) for n in ("C1", "C2", "C3", "C4"))
    card = Attach("C1", "C2", "C3", "C4", kind="edge4", plug=True, numbers=["1", "2", "3", "4"])
    module = Attach("C1", "C2", "C3", "C4", kind="mod4", plug=True, numbers=["1", "2", "3", "4"])

class Mod(Strip):
    part = "MOD4"
    T = Terminals(["1", "2", "3", "4"])
    cable = Attach("1", "2", "3", "4", kind="mod4", numbers=["1", "2", "3", "4"])

P, N = Rail.supply("P", "N")
with Location("Main"):
    R1 = ControlRelay("R1").spare("13", "14")
    CARD1 = Card("CARD1")
    MOD1 = Mod("MOD1")
    W1 = Patch("W1")
    MOD1.mount(W1)
    CARD1.mount(W1)
    CARD1.spare("A3", "A4")
with Sheet("S"):
    with power(P, ret=N):
        with wire(MOD1[1]): load(R1)
    CARD1.pin("A2", N)
"""


def test_a_cable_with_a_plug_at_each_end_has_no_flying_lead(tmp_path: Path) -> None:
    # Each core of W1 seats at a place at each end, so the row stays on the module's screw.
    for text in (
        PATCH,
        PATCH.replace(
            "    MOD1.mount(W1)\n    CARD1.mount(W1)\n", "    CARD1.mount(W1)\n    MOD1.mount(W1)\n"
        ),
    ):
        _, built = build_all(tmp_path, text)
        assert ("P", "MOD1:1") in ends(built)
        assert not any("W1:" in a or "W1:" in b for a, b in ends(built))


def molded(text: str) -> str:
    """Return *text* with the box written as a FieldBox, whose home run is molded on."""
    box = (
        "class Box4(FieldBox, connector=M12_4):\n"
        '    part = "BOX-4-CABLE"\n'
        '    BN, BU, WH, GN, YE, GY = (Pin(c, wires=1) for c in ("BN", "BU", "WH", "GN", "YE", "GY"))\n'
    ) + "".join(
        f'    port{n} = Attach("BN", "BU", "{lead}", kind="connector", numbers=["1", "3", "4"])\n'
        for n, lead in enumerate(("WH", "GN", "YE", "GY"), 1)
    )
    start, stop = text.index("class HomeRun"), text.index("PANEL, FIELD")
    return text[:start] + box + "\n" + text[stop:].replace(".mount(HomeRun(), ", ".mount(")


def test_a_core_of_a_field_box_keeps_its_own_color(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, molded(FIELD_BOX))
    cores = {
        end: row.color for row in wire_list(built) for end in (row.start, row.end) if "BOX1" in end
    }
    assert cores == {
        "BOX1:BN": "BRN",
        "BOX1:BU": "BLU",
        "BOX1:WH": "WHT",
        "BOX1:GN": "GRN",
        "BOX1:YE": "YEL",
        "BOX1:GY": "GRY",
    }


@pytest.mark.parametrize(
    ("said", "problem"),
    [
        ('color="GRN"', None),
        ('color="WHT"', "is GRN and not WHT, because it is the lead BOX1:GN."),
        ('gauge="18 AWG"', "is not 18 AWG, because it is the lead BOX1:GN."),
    ],
)
def test_a_detail_beside_the_number_of_a_core_of_a_field_box(
    tmp_path: Path, said: str, problem: str | None
) -> None:
    # The wire from the terminal TB1:4 to the core is the core, so no wire can take the detail.
    old, new = "wire(PX2, TB1[4]): sense", f'wire(PX2("7", {said})): sense'
    text = molded(FIELD_BOX)
    assert old in text
    text = text.replace(old, new)
    _, built = build_all(tmp_path, text)
    expected = [] if problem is None else [f"Wire 7 {problem}"]
    assert [f.problem for f in built.findings if f.level != "info"] == expected


@pytest.mark.parametrize("listed", [False, True])
def test_a_screw_of_a_field_box_is_no_core(tmp_path: Path, listed: bool) -> None:
    text = molded(FIELD_BOX).replace(
        '    part = "BOX-4-CABLE"\n', '    part = "BOX-4-CABLE"\n    FE = Earth("FE")\n'
    )
    if listed:
        # Pin 2 of each port is on the screw.
        text = text.replace('Attach("BN", "BU"', 'Attach("BN", "FE", "BU"')
        text = text.replace('numbers=["1", "3", "4"]', 'numbers=["1", "2", "3", "4"]')
        assert text.count('Attach("BN", "FE", "BU"') == 4
    text += 'BOX1.pin("FE", PE, color="GRN/YEL", gauge="14 AWG")\n'
    _, built = build_all(tmp_path, text)
    assert findings(built) == []
    (row,) = [row for row in wire_list(built) if "BOX1:FE" in (row.start, row.end)]
    assert (row.color, row.gauge) == ("GRN/YEL", "14 AWG")


# Two boxes with a screw each: a box with one port, and a box with two (issue #412).
SCREWS = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Earth, Pin, Shield

P, N = Rail.supply("P", neutral="N", volts="24vdc")
PE = Rail.earth("PE")

class One(FieldBox, connector=M12_4):
    part = "B-1"
    BN, BU, WH, YE = Pin("BN"), Pin("BU"), Pin("WH"), Pin("YE")
    SCREW
    port1 = Attach("BN", "BU", "WH", kind="connector", numbers=["1", "3", "4"])

class Two(FieldBox, connector=M12_4):
    part = "B-2"
    BN, BU, WH, GN, YE = Pin("BN"), Pin("BU"), Pin("WH"), Pin("GN"), Pin("YE")
    SCREW
    port1 = Attach("BN", "BU", "WH", kind="connector", numbers=["1", "3", "4"])
    port2 = Attach("BN", "BU", "GN", kind="connector", numbers=["1", "3", "4"])

class Prox(Sensor, connector=M12_4):
    part = "PX-1"

with Location("Main"):
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
with Location("Field"):
    PX1, PX2, PX3 = Prox("PX1"), Prox("PX2"), Prox("PX3")
    BOX1 = One("BOX1").mount(port1=PX1)
    BOX2 = Two("BOX2").mount(port1=PX2, port2=PX3)
with Sheet("S"):
    with power(P, ret=N):
ROWS
"""
SCREW_ROWS = [f"        with wire(PX{n}): load(R{n})\n" for n in (1, 2, 3)]


def screws(
    tmp_path: Path, screw: str, more: str = "", rows: str = "".join(SCREW_ROWS)
) -> BuiltProject:
    """Build `SCREWS` with the line *screw* in each box, and with *more* under the sheet."""
    text = SCREWS.replace("SCREW", screw).replace("ROWS\n", rows) + more
    return build_all(tmp_path, text)[1]


@pytest.mark.parametrize("box", ["BOX1", "BOX2"])
def test_a_wire_on_a_screw_of_a_field_box_takes_its_own_details(tmp_path: Path, box: str) -> None:
    wires = "".join(f'{b}.pin("FE", PE, color="GRN/YEL")\n' for b in ("BOX1", "BOX2"))
    built = screws(tmp_path, 'FE = Earth("FE")\n    gauge = "22 AWG"', wires)
    assert findings(built) == []
    rows = [row for row in wire_list(built) if box in row.start + row.end]
    said = {end: (row.color, row.gauge) for row in rows for end in (row.start, row.end)}
    assert said[f"{box}:FE"] == ("GRN/YEL", "")
    assert said[f"{box}:WH"] == ("WHT", "22 AWG")
    # The Cable column lists the core, and not the screw.
    cables = {row[1]: row[3] for row in field_list(built) if row[1].startswith(box)}
    assert (cables[f"{box}:FE"], cables[f"{box}:WH"]) == ("", f"{box}:WH")


@pytest.mark.parametrize("rows", [SCREW_ROWS, SCREW_ROWS[::-1]], ids=["in order", "reversed"])
@pytest.mark.parametrize("kind", ["Pin", "Earth"])
def test_a_screw_of_a_field_box_with_no_wire_is_a_finding(
    tmp_path: Path, kind: str, rows: list[str]
) -> None:
    built = screws(tmp_path, f'T1 = {kind}("T1")', rows="".join(rows))
    name = "T1" if kind == "Pin" else "T1 (Earth)"
    assert sorted(findings(built)) == [
        ("unconnected-pin", f"BOX1:{name} is unconnected"),
        ("unconnected-pin", f"BOX2:{name} is unconnected"),
    ]
    # No port uses the core YE, so it is spare.
    spares = {name for name in map(str, built.spares) if name.startswith("BOX")}
    assert spares == {"BOX1:YE", "BOX2:YE"}
    # The pages list the spare cores of a box, and a screw is none.
    cords = [cords for d in built.devices for cords in d.cords.values()]
    assert cords
    assert {core for each in cords for cord in each.cords for core in cord.spares} == {"YE"}


def test_a_row_to_a_screw_of_a_field_box_is_drawn_at_the_box(tmp_path: Path) -> None:
    rows = "    with power(PE):\n        feed(BOX1.FE)\n        feed(BOX2.FE)\n"
    built = screws(tmp_path, 'FE = Earth("FE")', rows="".join(SCREW_ROWS) + rows)
    assert findings(built) == []
    check_clean(built)
    printed = {text for page in texts(built, PRESETS["us"]) for text, _, _ in page}
    assert {text for text in printed if "FE" in text} == {"BOX1:FE", "BOX2:FE"}


@pytest.mark.parametrize("listed", [False, True])
def test_the_drain_of_a_cordset_is_a_lead(tmp_path: Path, listed: bool) -> None:
    """A cordset has no box, so it has no screw. The type makes no difference between its pins."""
    text = SCREWS.replace("SCREW", "pass").replace("ROWS\n", "".join(SCREW_ROWS))
    colors = 'colors = {1: "BN", 2: "SH", 3: "BU", 4: "BK"}' if listed else ""
    text = text.replace(
        "class Prox(",
        'class Cord(Cordset, connector=M12_4):\n    part = "C-1"\n    gauge = "22 AWG"\n'
        f'    {colors}\n    SH = Shield("SH")\n\nclass Prox(',
    )
    text = text.replace(
        '    BOX1 = One("BOX1").mount(port1=PX1)\n', '    CB1 = Cord("CB1")\n    PX1.mount(CB1)\n'
    )
    _, built = build_all(tmp_path, text)
    assert findings(built) == []
    assert "CB1:SH" in {str(pin) for pin in built.spares}
    _, built = build_all(tmp_path, text + 'CB1.pin("SH", PE)\n')
    assert findings(built) == []
    (row,) = [row for row in wire_list(built) if "CB1:SH" in (row.start, row.end)]
    assert (row.color, row.gauge) == ("", "22 AWG")


def test_leads_makes_a_core_of_a_pin_that_no_port_lists(tmp_path: Path) -> None:
    text = SCREWS.replace("SCREW", 'SH = Shield("SH")').replace("ROWS\n", "".join(SCREW_ROWS))
    for box in ("BOX1", "BOX2"):
        text = text.replace(f'("{box}")', f'("{box}", leads={{"SH": "BARE"}})')
    _, built = build_all(tmp_path, text)
    assert findings(built) == []
    assert {"BOX1:SH", "BOX2:SH"} <= {str(pin) for pin in built.spares}


def test_a_core_of_a_field_box_takes_a_note_and_a_screw_takes_none(tmp_path: Path) -> None:
    built = screws(
        tmp_path,
        'T1 = Pin("T1")',
        'BOX1.spare("YE", note="cut")\nBOX2.spare("YE", note="cut")\n'
        'BOX1.spare("T1", note="cut")\nBOX2.spare("T1", note="cut")\n',
    )
    assert findings(built) == [
        ("spare-note", "BOX1:T1 takes no note"),
        ("spare-note", "BOX2:T1 takes no note"),
    ]
    assert [(note.text, note.cores) for note in built.notes] == [("cut", ("YE",))] * 2
    check_clean(built)


def test_the_cores_under_an_empty_port_of_a_field_box_are_spare(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, molded(TWO))
    assert findings(built) == []
    assert box_ends(built) == HOME_RUN - {("BOX1:YE", "TB1:5"), ("BOX1:GY", "TB1:6")}
    assert {"BOX1:YE", "BOX1:GY"} <= {str(pin) for pin in built.spares}
    check_clean(built)


@pytest.mark.parametrize("box", ["a strip box", "a FieldBox"])
def test_an_unwired_sensor_output_over_a_lead_is_one_finding(tmp_path: Path, box: str) -> None:
    # The lead GY under PX4's output is no spare, and the sensor's pin reports the missing wire.
    text = FIELD_BOX.replace("        with wire(PX4, TB1[6]): sense(PLC1.x[4])\n", "")
    text = text.replace('"0V", "X5"', '"0V", "X4", "X5"')
    _, built = build_all(tmp_path, text if box == "a strip box" else molded(text))
    assert findings(built) == [("unconnected-pin", "PX4:BK is unconnected")]
    assert "BOX1:GY" not in {str(pin) for pin in built.spares}


# Sensor PX1 plugs into port 1 by an extension, whose molded plugs say which pin is which.
EXTENDED = FIELD_BOX.replace(
    "class HomeRun",
    'class M12Ext(Extension, connector=M12_4):\n    part = "EXT12"\n\nclass HomeRun',
    1,
).replace("port1=PX1", "port1=[M12Ext(), PX1]")


# The texts at PX1's pins. In a strip box PX1 prints its own colors. A FieldBox is a cable whose
# leads are loose at the panel, so PX1 prints the color of the lead that its output lands on.
# The core of the extension under pin 2 leads to a terminal of the strip box that no wire uses.
EXTENDED_TEXTS = {
    "a strip box": {"1 BN", "3 BU", "4 BK", "cable core 2 spare"},
    "a FieldBox": {"1 BN", "3 BU", "4 WH"},
}


@pytest.mark.parametrize("box", EXTENDED_TEXTS)
def test_a_sensor_on_an_extension_draws_as_one_in_the_port(tmp_path: Path, box: str) -> None:
    _, built = build_all(tmp_path, EXTENDED if box == "a strip box" else molded(EXTENDED))
    assert findings(built) == []
    assert box_ends(built) == HOME_RUN
    check_clean(built)
    printed = {text for page in texts(built, PRESETS["us"]) for text, _, _ in page}
    assert EXTENDED_TEXTS[box] <= printed


# Two valves on ports of a box with no home run, each on an extension. Their 0 V comes by `ret=`.
VALVES = """\
from dataclasses import dataclass

from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Connector, Load, Return

@dataclass(kw_only=True)
class Valve(Device):
    connector: Connector | None = M12_4
    prefix = "SV"
    coil = Load("BK", Return("BU"), symbol="coil")
    cord = Attach("BU", "BK", kind="connector", plug=True, numbers=["3", "4"])

class M12Ext(Extension, connector=M12_4):
    part = "EXT12"

class Box2(Strip, connector=M12_4):
    part, maker = "BOX-2", "Generic"
    N = Bank(["1.3", "2.3"])
    S = Terminals(["1.4", "2.4"])
    port1 = Attach("1.3", "1.4", kind="connector", numbers=["3", "4"])
    port2 = Attach("2.3", "2.4", kind="connector", numbers=["3", "4"])

P, N = Rail.supply("24V", neutral="0V", volts="24vdc")
with Location("Panel"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
with Location("Machine"):
    SV1 = Valve("SV1")
    SV2 = Valve("SV2")
    BOX1 = Box2("BOX1").mount(port1=[M12Ext(), SV1], port2=[M12Ext(), SV2])
with Sheet("Valves"):
    with power(P, ret=N):
        with wire(LS1.no): load(SV1)
        with wire(LS2.no): load(SV2)
"""


def _swapped(text: str) -> str:
    """Return *text* with the rows of LS1 and LS2 in the other order."""
    lines = text.splitlines(keepends=True)
    (one,) = [k for k, line in enumerate(lines) if "wire(LS1.no)" in line]
    (two,) = [k for k, line in enumerate(lines) if "wire(LS2.no)" in line]
    lines[one], lines[two] = lines[two], lines[one]
    return "".join(lines)


# The 0 V of each valve comes by a `.pin()`, and the block has no `ret=`.
PINNED = VALVES.replace('("SV1")', '("SV1").pin("BU", N)').replace(
    '("SV2")', '("SV2").pin("BU", N)'
)
PINNED = PINNED.replace("power(P, ret=N)", "power(P)")
# A row feeds the 0 V bank of the box, and the valves return to the bank.
FED_BOX = VALVES.replace("ret=N", "ret=BOX1.N") + "    with power(N): feed(BOX1.N)\n"
# SV1 is on port 1 alone. It has two coils with one return.
COILS = VALVES.replace(
    '    coil = Load("BK", Return("BU"), symbol="coil")\n',
    '    a = Load("BK", Return("BU"), symbol="coil")\n'
    '    b = Load("WH", Return("BU"), symbol="coil")\n',
)
for _old, _new in {
    'Attach("BU", "BK", kind="connector", plug=True, numbers=["3", "4"])': (
        'Attach("WH", "BU", "BK", kind="connector", plug=True, numbers=["2", "3", "4"])'
    ),
    'Terminals(["1.4", "2.4"])': 'Terminals(["1.4", "1.2", "2.4"])',
    'Attach("1.3", "1.4", kind="connector", numbers=["3", "4"])': (
        'Attach("1.2", "1.3", "1.4", kind="connector", numbers=["2", "3", "4"])'
    ),
    '    SV2 = Valve("SV2")\n': "",
    ", port2=[M12Ext(), SV2]": "",
    "load(SV1)": "load(SV1.a)",
    "load(SV2)": "load(SV1.b)",
}.items():
    assert _old in COILS
    COILS = COILS.replace(_old, _new)
JUMPERED = {
    "ret= at a rail": VALVES,
    "a .pin() at a rail": PINNED,
    "ret= at the bank of the box": FED_BOX,
    "two coils on one return": COILS,
    "two coils on one return, by a .pin()": COILS.replace(
        '("SV1")', '("SV1").pin("BU", N)'
    ).replace("power(P, ret=N)", "power(P)"),
}


@pytest.mark.parametrize("way", list(WAYS.values()), ids=list(WAYS))
@pytest.mark.parametrize("swapped", [False, True], ids=["as written", "swapped"])
@pytest.mark.parametrize("text", list(JUMPERED.values()), ids=list(JUMPERED))
def test_a_valve_on_an_extension_draws_the_0_v_terminal_of_its_port(
    text: str, swapped: bool, way: Style
) -> None:
    text = _swapped(text) if swapped else text
    check_grid(text, way)
    built = ferrule.build(_record(text))
    assert built.errors == []
    assert [f for f in package(built, way).findings if f.code == "page-mismatch"] == []
    (sheet,) = ladders(built)
    found = composed(built, sheet, way)
    drawn: dict[str | None, list[str]] = {}
    for glyph in found.glyphs:
        if glyph.kind == "end" and glyph.device != "BOX1":
            drawn.setdefault(glyph.device, []).extend(
                str(cell.w.pin)
                for (track, column), cell in sorted(found.cells.items())
                if track == glyph.track and column > glyph.column and cell.w and cell.w.pin
            )
    ends: dict[str | None, list[str]] = {"SV1": ["BOX1:1.3"], "SV2": ["BOX1:2.3"]}
    assert drawn == {tag: ends[tag] for tag in drawn}


@pytest.mark.parametrize("way", ["us", "iec"])
@pytest.mark.parametrize("swapped", [False, True])
def test_the_name_after_the_0_v_terminal_of_a_valve_gives_the_rail(swapped: bool, way: str) -> None:
    """It says "0V", and not "BOX1-2.3 / 0V", because the wire of the valve comes from the rail."""
    built = ferrule.build(_record(_swapped(PINNED) if swapped else PINNED))
    (sheet,) = ladders(built)
    found = composed(built, sheet, WAYS[way])
    assert {glyph.text for glyph in found.glyphs if glyph.kind == "return"} == {"0V"}


def _redrawn(text: str, change: Callable[[Port], Port]) -> list[str]:
    """Return the `page-mismatch` messages of drawing *text* after *change* to each port of a screw or a name."""
    built = ferrule.build(_record(text))
    (sheet,) = ladders(built)
    found = composed(built, sheet, WAYS["us"])
    cells = {
        at: replace(cell, w=change(cell.w)) if cell.w and cell.token in ("screw", "name") else cell
        for at, cell in found.cells.items()
    }
    return [f.message for f in mismatches(built, sheet, [replace(found, cells=cells)])]


PORT_1, PORT_2 = TerminalId("BOX1", "1.3"), TerminalId("BOX1", "2.3")


def test_a_return_that_ends_at_the_name_of_another_terminal_of_the_bar_is_a_fault() -> None:
    def named(port: Port) -> Port:
        return replace(port, names=(PORT_2,)) if port.pin is None and not port.names else port

    (told,) = _redrawn(PINNED, named)
    assert "what feeds BOX1:1.3 is not drawn" in told


def test_a_return_drawn_at_another_terminal_of_the_bar_is_a_fault() -> None:
    """The plug of SV1 sits on BOX1:1.3, and no wire joins SV1:BU to BOX1:2.3."""

    def moved(port: Port) -> Port:
        return replace(port, pin=PORT_2) if port.pin == PORT_1 else port

    (told,) = _redrawn(COILS, moved)
    assert "the line that joins SV1:BU and BOX1:2.3 runs to no other pin" in told
    assert "BOX1:2.3 is drawn as a terminal, but no wire of this sheet ends at it" in told


@pytest.mark.parametrize("mounts", ["port1=PX2, port2=PX3", "port2=PX3, port1=PX2"])
@pytest.mark.parametrize(("core", "sensor"), [("WH", "PX2"), ("GN", "PX3")])
def test_a_row_from_a_core_of_a_field_box_starts_at_the_sensor_on_that_core(
    tmp_path: Path, core: str, sensor: str, mounts: str
) -> None:
    """On another sheet, the page is the one of a row from the pin of that sensor."""
    text = SCREWS.replace("SCREW", "pass").replace("ROWS\n", "".join(SCREW_ROWS))
    text = text.replace("port1=PX2, port2=PX3", mounts)
    text = text.replace("    R3 = ", '    R4 = ControlRelay("R4").spare("contact")\n    R3 = ')
    row = '\nwith Sheet("T"):\n    with power({}["{}"], ret=N): load(R4)\n'
    drawn = []
    for start in (("BOX2", core), (sensor, "BK")):
        _, built = build_all(tmp_path, text + row.format(*start))
        assert findings(built) == []
        drawn.append([texts(built, PRESETS[name]) for name in ("us", "iec")])
    assert drawn[0] == drawn[1]
    assert [text for text, _, _ in drawn[0][0][-1] if text.startswith("PX")] == [f"{sensor}-BK"]


# A box whose fourth core has a name that is no color.
NUMBERED = SCREWS.replace("SCREW", 'FOUR = Pin("4")').replace("ROWS\n", "".join(SCREW_ROWS))


def test_leads_in_the_class_of_a_field_box_makes_a_core_of_a_pin(tmp_path: Path) -> None:
    _, built = build_all(tmp_path, NUMBERED)
    found = [f for f in built.findings if f.level != "info"]
    assert [f.message for f in found] == ["BOX1:4 is unconnected", "BOX2:4 is unconnected"]
    code = 'leads = {"4": "GRY"}'
    for each, name in zip(found, ("One", "Two"), strict=True):
        assert each.hint.endswith(
            f". If it is a core of the cable, state its color in the class {name}: {code}"
        )
    text = NUMBERED.replace('    FOUR = Pin("4")\n', f'    FOUR = Pin("4")\n    {code}\n')
    text += 'BOX1.pin("4", P)\n'
    _, built = build_all(tmp_path, text)
    assert findings(built) == []
    assert "BOX2:4" in {str(pin) for pin in built.spares}
    (row,) = [row for row in wire_list(built) if "BOX1:4" in (row.start, row.end)]
    assert row.color == "GRY"


def test_a_declaration_gives_a_lead_of_its_class_another_color(tmp_path: Path) -> None:
    text = NUMBERED.replace('Pin("4")\n', 'Pin("4")\n    leads = {"4": "GRY", "YE": "PNK"}\n')
    text = text.replace('One("BOX1")', 'One("BOX1", leads={"4": "BLK"})')
    _, built = build_all(tmp_path, text)
    assert findings(built) == []
    leads = {d.tag: d.leads for d in built.devices if d.tag.startswith("BOX")}
    assert leads == {"BOX1": {"4": "BLK", "YE": "PNK"}, "BOX2": {"4": "GRY", "YE": "PNK"}}


@pytest.mark.parametrize(
    ("leads", "code", "message", "caret"),
    [
        ('= {"9": "GRY"}', "part-class", "'9' is not one of BOX1's pins", '"9"'),
        ('= {"4": "ORNGE"}', "color-unknown", "'ORNGE' is not a color", '"ORNGE"'),
        ('= "GRY"', "part-class", "'GRY' is not a dict from each pin", "leads"),
        (': dict = {"4": "GRY"}', "part-class", "the annotation makes leads a keyword", "leads"),
    ],
)
def test_a_wrong_leads_in_a_class_is_one_finding_at_the_class(
    tmp_path: Path, leads: str, code: str, message: str, caret: str
) -> None:
    before, after = NUMBERED.split('    FOUR = Pin("4")\n', 1)
    # The second box of the class adds no finding.
    text = f'{before}    FOUR = Pin("4")\n    leads{leads}\n{after}'.replace(
        'BOX1 = One("BOX1").mount(port1=PX1)',
        'BOX1 = One("BOX1").mount(port1=PX1); BOX3 = One("BOX3")',
    )
    _, built = build_all(tmp_path, text)
    (found,) = [f for f in built.findings if f.code == code]
    assert found.message.startswith(message)
    assert (caret_text(found), found.where.line) == (caret, line_of(text, "    leads"))


# Sensor PX1 plugs into a box or a cordset by an extension with a screw FE.
SCREW_EXTENSION = (
    SCREWS.replace("SCREW", "pass")
    .replace("ROWS\n", "".join(SCREW_ROWS))
    .replace(
        "class Prox(",
        'class Ext(Extension, connector=M12_4):\n    part = "E-1"\n    gauge = "22 AWG"\n'
        '    FE = Earth("FE")\n\nclass Cord(Cordset, connector=M12_4):\n    part = "C-1"\n\n'
        "class Prox(",
    )
)
UNDER_THE_EXTENSION = {
    "a FieldBox": 'Y1 = Ext("Y1"); BOX1 = One("BOX1").mount(port1=[Y1, PX1])',
    "a cordset": 'Y1 = Ext("Y1"); PX1.mount([Y1, Cord("CB1")])',
}


@pytest.mark.parametrize("under", UNDER_THE_EXTENSION)
def test_a_screw_of_an_extension_is_no_core(tmp_path: Path, under: str) -> None:
    text = SCREW_EXTENSION.replace(
        'BOX1 = One("BOX1").mount(port1=PX1)', UNDER_THE_EXTENSION[under]
    )
    _, built = build_all(tmp_path, text)
    (open_screw,) = [f for f in built.findings if f.level != "info"]
    assert open_screw.message == "Y1:FE (Earth) is unconnected"
    # The code of the hint connects the screw, and nothing asks for a lead on it.
    _, built = build_all(tmp_path, text + "Y1.pin(Earth, PE)\n")
    assert findings(built) == []
    check_clean(built)
    (row,) = [row for row in wire_list(built) if "Y1:FE" in (row.start, row.end)]
    assert (row.color, row.gauge) == ("GRN", "")
    (cable,) = [row[3] for row in field_list(built) if row[1] == "Y1:FE"]
    assert cable == ""
    (extension,) = [d for d in built.devices if d.tag == "Y1"]
    assert extension.cores == ("1", "2", "3", "4")


def test_an_extension_with_a_drain_that_both_plugs_carry_keeps_it_as_a_core(tmp_path: Path) -> None:
    text = SCREW_EXTENSION.replace('FE = Earth("FE")', 'pin_4 = Shield("4")').replace(
        'BOX1 = One("BOX1").mount(port1=PX1)', UNDER_THE_EXTENSION["a FieldBox"]
    )
    _, built = build_all(tmp_path, text)
    (extension,) = [d for d in built.devices if d.tag == "Y1"]
    assert extension.cores == ("1", "2", "3", "4")
