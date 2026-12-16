"""The BOM: a line for each part number, with the maker and description from the shop's parts file."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_resolve import reverse

import ferrule
from ferrule.bom import (
    COLUMNS,
    PARTS,
    PartRow,
    bom,
    bom_csv,
    bom_findings,
    find_parts,
    read_parts,
)
from ferrule.built import BuiltProject
from ferrule.cli import main

ROOT = Path(__file__).parent.parent
TUMBLER = ROOT / "examples" / "tumbler" / "tumbler.py"
PUMP = ROOT / "examples" / "pump" / "pump.py"
NO_LOCK = Path("no-such-folder") / "ferrule.lock"


@pytest.fixture(scope="module")
def tumbler() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER), lock=NO_LOCK)


def test_the_examples_read_the_parts_file_of_the_repo() -> None:
    assert find_parts(TUMBLER) == ROOT / PARTS
    assert find_parts(PUMP) == ROOT / PARTS


def test_tumbler_bom(tumbler: BuiltProject) -> None:
    lines = bom(tumbler, read_parts(ROOT / PARTS))
    # The parts that the drawing names. PWS1 and T1 have no row in the parts file.
    assert [line for line in lines if line[0]] == [
        (
            "C0-04THM",
            "Click",
            "AutomationDirect",
            "Thermocouple input module, 4 channels",
            "1",
            "AI2",
            "logic_draw 25 mA",
        ),
        (
            "C0-10DD2E-D",
            "Click",
            "AutomationDirect",
            "PLC CPU, 8 inputs, 6 outputs",
            "1",
            "PLC1",
            "output_max_per_point 0.1 A; output_max_per_common 0.6 A; "
            "output_inrush_max 150 mA; output_inrush_time 10 ms; logic_draw 120 mA",
        ),
        ("PSR-24-120-3", "PowerSupply", "", "", "1", "PWS1", ""),
        # The parts file states no vendor for RS4N-DE.
        (
            "RS4N-DE",
            "RelayModule",
            "",
            "Relay module, 4 channels, 24 V coils",
            "1",
            "R5-8",
            "coil_draw 200 mW; coil_volts 24 VDC",
        ),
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


def test_tumbler_reports_each_part_number_with_no_row(
    tumbler: BuiltProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A finding names the parts file relative to the working folder.
    monkeypatch.chdir(ROOT)
    found = bom_findings(tumbler, read_parts(ROOT / PARTS))
    assert [(f.code, f.level, f.message, f.where.line) for f in found] == [
        ("part-not-listed", "info", "PSR-24-120-3 has no row in parts/parts.csv", 31),
        ("part-not-listed", "info", "PH50MLI has no row in parts/parts.csv", 32),
    ]
    assert found[0].frames[0].lines[0].startswith('PWS1 = PowerSupply("PWS1", part=')


def test_pump_bom() -> None:
    built = ferrule.build(ferrule.record(PUMP), lock=NO_LOCK)
    catalog = read_parts(find_parts(PUMP))
    assert bom_findings(built, catalog) == []
    text = bom_csv(built, catalog).splitlines()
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
        'C0-10DD2E-D,Click,AutomationDirect,"PLC CPU, 8 inputs, 6 outputs",1,PLC1,'
    )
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


def write_parts(folder: Path, text: str) -> Path:
    path = folder / PARTS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_devices_of_one_part_share_a_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    built = built_relays(tmp_path)
    catalog = read_parts(write_parts(tmp_path, "part,vendor,description\nX-1,Acme,Relay\n"))
    assert bom(built, catalog) == [
        ("", "PowerSupply", "", "", "1", "PS1", ""),
        ("X-1", "ControlRelay", "Acme", "Relay", "2", "R1, R2", ""),
        ("Y-2", "ControlRelay", "", "", "1", "R3", ""),
    ]
    assert [f.message for f in bom_findings(built, catalog)] == [
        "Y-2 has no row in parts/parts.csv"
    ]


def test_a_part_with_no_row_is_one_info_at_each_device_that_uses_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    built = built_relays(tmp_path)
    catalog = read_parts(write_parts(tmp_path, "part\nZ-9\n"))
    found = bom_findings(built, catalog)
    assert [(f.code, f.level) for f in found] == [("part-not-listed", "info")] * 2
    assert [(f.where.line, f.label) for f in found[0].frames] == [
        (10, "X-1 has no row in parts/parts.csv"),
        (9, "also here"),
    ]
    assert found[0].hint == (
        "Add a row for X-1 to parts/parts.csv with its vendor and description. "
        "Until then the BOM leaves its maker and description blank."
    )


def test_with_no_parts_file_one_info_says_so(tmp_path: Path) -> None:
    built = built_relays(tmp_path)
    (found,) = bom_findings(built, read_parts(None))
    assert (found.code, found.level, found.where.line) == ("no-parts-file", "info", 10)
    assert found.message == "no parts file describes this part or the 1 other part number"
    assert found.hint.startswith(
        "No parts/parts.csv is in the drawing file's folder or a folder above it, "
        "up to the folder that holds .git. Add one, or name one with --parts."
    )


def test_the_search_for_the_parts_file_stops_at_the_folder_that_holds_git(
    tmp_path: Path,
) -> None:
    write_parts(tmp_path, "part\n")
    repo = tmp_path / "repo"
    drawing = repo / "panels" / "relays.py"
    drawing.parent.mkdir(parents=True)
    (repo / ".git").mkdir()
    assert find_parts(drawing) is None
    # The folder that holds .git is searched too.
    inside = write_parts(repo, "part\n")
    assert find_parts(drawing) == inside


def test_the_bom_does_not_change_when_the_file_is_reordered(tmp_path: Path) -> None:
    path = tmp_path / "relays.py"
    path.write_text(RELAYS, encoding="utf-8")
    catalog = read_parts(None)
    first = ferrule.build(ferrule.record(path))
    project = reverse(ferrule.record(path))
    project.devices.reverse()
    again = ferrule.build(project)
    assert bom(again, catalog) == bom(first, catalog)
    assert bom_findings(again, catalog) == bom_findings(first, catalog)


def test_a_part_number_in_two_rows_is_a_warning_and_the_first_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    path = write_parts(tmp_path, "part,vendor,description\nX-1,Acme,Relay\n,,\nX-1,Other,Relay\n")
    catalog = read_parts(path)
    assert catalog.rows["X-1"].maker == "Acme"
    (found,) = catalog.findings
    assert (found.code, found.level) == ("part-twice", "warning")
    assert [(f.where.line, f.label) for f in found.frames] == [
        (4, "X-1 is in parts/parts.csv twice"),
        (2, "first here"),
    ]


def test_a_parts_file_needs_a_part_column(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    catalog = read_parts(write_parts(tmp_path, "number,vendor\nX-1,Acme\n"))
    assert catalog.rows == {}
    assert [(f.code, f.level, f.where.line, f.message) for f in catalog.findings] == [
        ("parts-file", "warning", 1, "parts/parts.csv has no part column in its header")
    ]
    # A file that was not read adds no info for each part.
    assert [f.code for f in bom_findings(built_relays(tmp_path), catalog)] == ["parts-file"]


def test_a_parts_file_with_no_vendor_or_description_column_is_read(tmp_path: Path) -> None:
    catalog = read_parts(write_parts(tmp_path, "part\nX-1\n"))
    assert catalog.findings == []
    assert (catalog.rows["X-1"].maker, catalog.rows["X-1"].description) == ("", "")


def test_a_column_name_may_be_in_any_case_with_spaces_around_it(tmp_path: Path) -> None:
    catalog = read_parts(write_parts(tmp_path, " Part , VENDOR,Description \nX-1 , Acme ,Relay\n"))
    assert catalog.findings == []
    assert catalog.rows["X-1"] == PartRow("X-1", "Acme", "Relay", 2)


def test_a_line_break_inside_a_quoted_cell_keeps_the_line_numbers(tmp_path: Path) -> None:
    text = 'part,description\nX-1,"Relay,\nsocket"\nX-1,Again\n'
    (found,) = read_parts(write_parts(tmp_path, text)).findings
    # A row is cited at the line where it starts, so the first X-1 is on line 2.
    assert [f.where.line for f in found.frames] == [4, 2]


def test_a_quote_that_is_never_closed_is_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    # The quote on line 2 would swallow the rows of X-2 and X-3 into one cell.
    text = 'part,description\nX-1,"Relay\nX-2,Fuse\nX-3,Lamp\n'
    catalog = read_parts(write_parts(tmp_path, text))
    assert (catalog.rows, catalog.read) == ({}, False)
    assert [(f.code, f.level, f.where.line, f.message) for f in catalog.findings] == [
        ("parts-file", "warning", 2, "parts/parts.csv has a quote on line 2 that is never closed")
    ]


def test_a_cell_too_long_for_the_csv_module_is_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    text = f"part,description\nX-1,Relay\nX-2,{'x' * 200_000}\n"
    catalog = read_parts(write_parts(tmp_path, text))
    assert catalog.rows == {}
    (found,) = catalog.findings
    assert (found.code, found.level, found.where.line) == ("parts-file", "warning", 3)
    assert found.message.startswith("parts/parts.csv is not CSV that ferrule can read, from line 3")
    # A file that was not read adds no info for each part.
    assert [f.code for f in bom_findings(built_relays(tmp_path), catalog)] == ["parts-file"]


def test_a_parts_file_that_is_not_utf8_is_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    path = write_parts(tmp_path, "")
    path.write_bytes(b"part,description\nX-1,\xb0 relay\n")
    assert [(f.code, f.level, f.message) for f in read_parts(path).findings] == [
        ("parts-file", "warning", "parts/parts.csv is not UTF-8 text")
    ]


def test_a_parts_file_that_cannot_be_read_is_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    catalog = read_parts(Path("missing.csv"))
    assert catalog.rows == {}
    (found,) = catalog.findings
    assert (found.code, found.level) == ("parts-file", "warning")
    assert found.message.startswith("missing.csv can't be read: ")


def test_build_writes_the_bom_and_check_reports_the_parts_with_no_row(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "relays.py"
    path.write_text(RELAYS, encoding="utf-8")
    write_parts(tmp_path, "part,vendor,description\nX-1,Acme,Relay\n")
    assert main(["check", "--concise", str(path)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 2
    assert out[0].endswith(
        "relays.py:11:29: info[part-not-listed]: Y-2 has no row in parts/parts.csv"
    )
    assert out[1] == "0 errors, 0 warnings, 1 info."
    assert main(["build", str(path)]) == 0
    text = (tmp_path / "relays.bom.csv").read_text(encoding="utf-8")
    assert text.splitlines()[2] == 'X-1,ControlRelay,Acme,Relay,2,"R1, R2",'


def test_parts_names_the_parts_file_for_check_and_build(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "relays.py"
    path.write_text(RELAYS, encoding="utf-8")
    # The nearest parts file lists neither part. --parts names one that lists both.
    write_parts(tmp_path, "part\n")
    shop = tmp_path / "shop.csv"
    shop.write_text("part,vendor\nX-1,Acme\nY-2,Acme\n", encoding="utf-8")
    assert main(["check", "--concise", "--parts", str(shop), str(path)]) == 0
    assert capsys.readouterr().out.splitlines() == ["0 errors, 0 warnings."]
    assert main(["build", "--parts", "shop.csv", str(path)]) == 0
    text = (tmp_path / "relays.bom.csv").read_text(encoding="utf-8")
    assert text.splitlines()[3] == "Y-2,ControlRelay,Acme,,1,R3,"
    # A parts file that can't be read is a warning, and the build goes on.
    assert main(["check", "--concise", "--parts", "missing.csv", str(path)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[-2].startswith("missing.csv:1: warning[parts-file]: missing.csv can't be read")
    assert out[-1] == "0 errors, 1 warning."
