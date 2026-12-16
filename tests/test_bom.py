"""The BOM: a line for each part number, with its devices, and a line for each item that has none."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_resolve import reverse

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
    # The parts that the drawing names. The Maker and Description columns stay empty.
    assert [line for line in lines if line[0]] == [
        ("C0-04THM", "Click", "", "", "1", "AI2", "logic_draw 25 mA"),
        (
            "C0-10DD2E-D",
            "Click",
            "",
            "",
            "1",
            "PLC1",
            "output_max_per_point 0.1 A; output_max_per_common 0.6 A; "
            "output_inrush_max 150 mA; output_inrush_time 10 ms; logic_draw 120 mA",
        ),
        ("PSR-24-120-3", "PowerSupply", "", "", "1", "PWS1", ""),
        ("RS4N-DE", "RelayModule", "", "", "1", "R5-8", "coil_draw 200 mW; coil_volts 24 VDC"),
        ("PH50MLI", "Transformer", "", "", "1", "T1", ""),
    ]
    # Each device with no part number has a line of its own, and so does each strip, the bars
    # of each bank and each cable. The lines come in the order of the tags.
    assert [line[5] for line in lines] == [
        "AI2", "AS1", "AUX1", "AUX2", "C1", "C2", "CB1", "FU1", "HMI1", "LS1", "LS2", "LS3",
        "LS4", "MTR1", "MTR2", "OL1", "OL2", "PLC1", "PWS1", "R3", "R4", "R5-8", "SV1", "T1",
        "TB1", "TB2", "TB3", "TB4", "TB5", "TB5:N", "TH1", "TS1", "TS2", "cbl1", "cbl2", "eth1",
    ]  # fmt: skip
    assert ("", "Prox3W", "", "", "1", "LS4", "") in lines
    # A strip's line counts the terminals that its declaration lists.
    assert ("", "Strip", "", "", "", "TB1", "") in lines
    assert ("", "Strip", "", "", "4", "TB5", "") in lines
    assert ("", "Jumper bars", "", "", "1", "TB5:N", "") in lines
    assert ("", "Cable", "", "", "1", "eth1", "") in lines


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
    assert text[9].startswith("C0-10DD2E-D,Click,,,1,PLC1,")
    assert text[10:] == [",PowerSupply,,,1,PS1,"]


RELAYS = """\
from ferrule import *
from ferrule.hardware.generic import *

MAIN = Location("Main")
PE = Rail("PE", earth=True)
with MAIN:
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE).unused("L1", "L2", "L3")
    P, N = PS1.pos("24vdc"), PS1.neg("0vdc")
    R2 = ControlRelay("R2", part="X-1").unused("contact")
    R1 = ControlRelay("R1", part="X-1").unused("contact")
    R3 = ControlRelay("R3", part="Y-2").unused("contact")

with Sheet("S"):
    with power(P, ret=N):
        load(R1)
        load(R2)
        load(R3)
"""


def built_relays(tmp_path: Path) -> BuiltProject:
    path = tmp_path / "relays.py"
    path.write_text(RELAYS, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert built.findings == []
    return built


def test_devices_of_one_part_share_a_line(tmp_path: Path) -> None:
    assert bom(built_relays(tmp_path)) == [
        ("", "PowerSupply", "", "", "1", "PS1", ""),
        ("X-1", "ControlRelay", "", "", "2", "R1, R2", ""),
        ("Y-2", "ControlRelay", "", "", "1", "R3", ""),
    ]


def test_the_bom_does_not_change_when_the_file_is_reordered(tmp_path: Path) -> None:
    path = tmp_path / "relays.py"
    path.write_text(RELAYS, encoding="utf-8")
    first = ferrule.build(ferrule.record(path))
    project = reverse(ferrule.record(path))
    project.devices.reverse()
    again = ferrule.build(project)
    assert bom(again) == bom(first)


def test_build_writes_the_bom_and_check_reports_nothing_about_parts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "relays.py"
    path.write_text(RELAYS, encoding="utf-8")
    assert main(["check", "--concise", str(path)]) == 0
    assert capsys.readouterr().out.splitlines() == ["0 errors, 0 warnings."]
    assert main(["build", str(path)]) == 0
    text = (tmp_path / "relays.bom.csv").read_text(encoding="utf-8")
    assert text.splitlines()[2] == 'X-1,ControlRelay,,,2,"R1, R2",'
