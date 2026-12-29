"""The BOM: a line for each part number, with its devices, and a line for each item that has none."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_resolve import reverse
from texts import without_ratings

import ferrule
from ferrule.bom import COLUMNS, bom, bom_csv
from ferrule.built import BuiltProject
from ferrule.cli import main

ROOT = Path(__file__).parent.parent
TUMBLER = ROOT / "examples" / "tumbler" / "tumbler.py"
PUMP = ROOT / "examples" / "pump" / "pump.py"
NO_LOCK = Path("no-such-folder") / "ferrule.lock"


@pytest.fixture(scope="module")
def tumbler() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER), lock=NO_LOCK)


def test_tumbler_bom(tumbler: BuiltProject) -> None:
    lines = bom(tumbler)
    # The parts that the drawing names, with the maker and the short description of each part class.
    assert [line for line in lines if line[0]] == [
        (
            "C0-04THM",
            "PlcModule",
            "AutomationDirect",
            "4-Channel Thermocouple Input Module",
            "1",
            "AI2",
        ),
        (
            "SC-E04P-24VAC",
            "Contactor",
            "Fuji Electric",
            "SC-E04P series IEC contactor, 18 A, 24 VAC (60 Hz) coil",
            "2",
            "C1, C2",
        ),
        (
            "GMCB-3D-1",
            "Breaker",
            "Gladiator",
            "Miniature supplementary protector, 1 A, 3-pole, D curve",
            "1",
            "CB1",
        ),
        (
            "CM5-T4W",
            "HMI",
            "AutomationDirect",
            "C-more CM5 series touch screen HMI, 4 in color TFT LCD",
            "1",
            "HMI1",
        ),
        (
            "TK26E-005",
            "Overload",
            "Fuji Electric",
            "TK26E series thermal overload relay, 5.0-7.5 A",
            "1",
            "OL1",
        ),
        (
            "TK26E-1P7",
            "Overload",
            "Fuji Electric",
            "TK26E series thermal overload relay, 1.7-2.6 A",
            "1",
            "OL2",
        ),
        (
            "C0-10DD2E-D",
            "PlcModule",
            "AutomationDirect",
            "8 DC Input/6 Sourcing DC Output Micro PLC",
            "1",
            "PLC1",
        ),
        (
            "PSR-24-120-3",
            "PowerSupply",
            "AutomationDirect",
            "PSR Series DC switching power supply, 3-phase input, 24 VDC @ 5A/120W",
            "1",
            "PWS1",
        ),
        (
            "KPR-SCE-24VAC/DC-1C",
            "ControlRelay",
            "Klemsan",
            "Interface relay, 24 VAC/VDC coil, SPDT, 6 A",
            "1",
            "R4",
        ),
        (
            "RS4N-DE",
            "RelayModule",
            "Fuji Electric",
            "Fuji Electric card relay, in-socket mount, finger-safe, 24 VDC coil voltage, "
            "4PST, (4) N.O., 5A contact rating, screw terminal(s).",
            "1",
            "R5-8",
        ),
        # The part class of R5-8 mounts four relays itself. They ship with it, so the
        # line orders none.
        (
            "RB105-DE",
            "ControlRelay",
            "Fuji Electric",
            "Fuji Electric card relay, socket mount, encapsulated, 24 VDC coil voltage, SPST, "
            "(1) N.O., 5A contact rating, 4-pin.",
            "",
            "4 included with R5-8",
        ),
        (
            "PH50MLI",
            "Transformer",
            "Hammond",
            "HPS Imperator control transformer, 50 VA",
            "1",
            "T1",
        ),
        (
            "ZL-RTB20",
            "Strip",
            "AutomationDirect",
            "ZIPLink feedthrough connector module, 20-pole",
            "1",
            "ZL1",
        ),
        (
            "ZL-C0-CBL20",
            "BreakoutCable",
            "AutomationDirect",
            "ZIPLink cable for module with 20 terminals to 24-pin connector, 24 AWG, 0.5 m",
            "1",
            "ZL1",
        ),
    ]
    # Each device with no part number has a line of its own, and so does each strip, the bars
    # of each bank and each cable. The lines come in the order of the tags, and the line of
    # the included relays comes after the line of the device that includes them.
    assert [line[5] for line in lines] == [
        "AI2", "AS1", "AUX1", "AUX2", "C1, C2", "CB1", "FU1", "GND", "HMI1", "LS1", "LS2",
        "LS3", "LS4", "MTR1", "MTR2", "OL1", "OL2", "PLC1", "PWS1", "R3", "R4", "R5-8",
        "4 included with R5-8", "SV1", "T1",
        "TB1", "TB1:L1", "TB1:L2", "TB1:L3", "TB2", "TB2:N", "TB2:P", "TB3", "TB3:A", "TB3:B",
        "TB4", "TB5", "TB5:N", "TH1", "TS1", "TS2", "ZL1", "ZL1", "cbl1", "cbl2", "eth1",
    ]  # fmt: skip
    assert ("", "Sensor", "", "", "1", "LS4") in lines
    # A stand-in states no part number, so the Type column names it.
    assert ("", "TumblerLimitSwitch", "", "", "1", "LS1") in lines
    assert ("", "TumblerFuse", "", "", "1", "FU1") in lines
    # A strip's line counts the terminals that its declaration lists.
    assert ("", "Strip", "", "", "10", "TB2") in lines
    assert ("", "Strip", "", "", "6", "TB5") in lines
    assert ("", "Jumper bars", "", "", "1", "TB5:N") in lines
    assert ("", "Cable", "", "", "1", "eth1") in lines


def test_pump_bom() -> None:
    built = ferrule.build(ferrule.record(PUMP), lock=NO_LOCK)
    text = bom_csv(built).splitlines()
    assert text[0] == ",".join(COLUMNS)
    assert [line.split(",")[:2] + [line.split(",")[5]] for line in text[1:9]] == [
        ["", "Breaker", "CB1"],
        ["", "Breaker", "CB2"],
        ["", "ControlRelay", "CR1"],
        ["", "LimitSwitch", "LS1"],
        ["", "LimitSwitch", "LS2"],
        ["", "Contactor", "M1"],
        ["", "Motor", "MTR1"],
        ["", "Overload", "OL1"],
    ]
    assert text[9].startswith(
        "C0-10DD2E-D,PlcModule,AutomationDirect,8 DC Input/6 Sourcing DC Output Micro PLC,1,PLC1"
    )
    assert text[10:] == [",PowerSupply,,,1,PS1"]


RELAYS = """\
from ferrule import *
from ferrule.hardware.generic import *


class X1(ControlRelay):
    part = "X-1"
    maker = "Maker A"
    catalog = "Relay, 24 VDC coil"


class Y2(ControlRelay):
    part = "Y-2"


MAIN = Location("Main")
PE = Rail.earth("PE")
with MAIN:
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE).spare("L", "N")
    P, N = PS1.pos("24vdc"), PS1.neg("0vdc")
    R2 = X1("R2").spare("contact")
    R1 = X1("R1").spare("contact")
    R3 = Y2("R3").spare("contact")

with Sheet("S"):
    with power(P, ret=N):
        load(R1)
        load(R2)
        load(R3)
"""


def built_relays(tmp_path: Path, text: str = RELAYS) -> BuiltProject:
    path = tmp_path / "relays.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert without_ratings(built.findings) == []
    return built


def test_devices_of_one_part_share_a_line(tmp_path: Path) -> None:
    assert bom(built_relays(tmp_path)) == [
        ("", "PowerSupply", "", "", "1", "PS1"),
        ("X-1", "ControlRelay", "Maker A", "Relay, 24 VDC coil", "2", "R1, R2"),
        ("Y-2", "ControlRelay", "", "", "1", "R3"),
    ]


def test_the_type_of_a_subclass_of_a_part_class_is_the_generic_type(tmp_path: Path) -> None:
    # Tall states no part number of its own, so it is a device of Y-2, and its type is the
    # first class up from Tall that states no part number.
    text = RELAYS.replace("\nMAIN = ", "class Tall(Y2):\n    pass\n\n\nMAIN = ", 1)
    text = text.replace('R3 = Y2("R3")', 'R3 = Tall("R3")')
    built = built_relays(tmp_path, text)
    assert ("Y-2", "ControlRelay", "", "", "1", "R3") in bom(built)
    (r3,) = [d for d in built.devices if d.tag == "R3"]
    assert (r3.type, r3.generic, r3.part) == ("Tall", "ControlRelay", "Y-2")


@pytest.mark.parametrize(
    ("body", "catalog"),
    [("", ""), ('    catalog = "Relay, 12 VDC coil"\n', "Relay, 12 VDC coil")],
    ids=["no-text", "own-text"],
)
def test_a_subclass_that_states_another_part_keeps_the_maker_and_not_the_text(
    tmp_path: Path, body: str, catalog: str
) -> None:
    # X12 is another part number than X1. Its line never shows the X-1's text, so a shop
    # can't print one part's description on another part's line.
    part_class = f'class X12(X1):\n    part = "X-12"\n{body}\n\n'
    text = RELAYS.replace("\nMAIN = ", f"{part_class}MAIN = ", 1)
    text = text.replace('R3 = Y2("R3")', 'R3 = X12("R3")')
    assert ("X-12", "ControlRelay", "Maker A", catalog, "1", "R3") in bom(
        built_relays(tmp_path, text)
    )


def test_the_bom_does_not_change_when_the_file_is_reordered(tmp_path: Path) -> None:
    path = tmp_path / "relays.py"
    path.write_text(RELAYS, encoding="utf-8")
    first = ferrule.build(ferrule.record(path))
    project = reverse(ferrule.record(path))
    again = ferrule.build(project)
    assert bom(again) == bom(first)


def test_build_writes_the_bom_and_check_reports_nothing_about_parts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "relays.py"
    path.write_text(RELAYS, encoding="utf-8")
    # A preset keeps the `style-default` info out of the output.
    (tmp_path / "ferrule.toml").write_text('style = "us"\n', encoding="utf-8")
    assert main(["check", "--concise", str(path)]) == 0
    *notes, last = capsys.readouterr().out.splitlines()
    (note,) = notes
    assert "info[rating-missing]: PS1 states no rating" in note
    assert last == "0 errors, 0 warnings, 1 info."
    assert main(["build", str(path)]) == 0
    text = (tmp_path / "relays.bom.csv").read_text(encoding="utf-8")
    assert text.splitlines()[2] == 'X-1,ControlRelay,Maker A,"Relay, 24 VDC coil",2,"R1, R2"'
