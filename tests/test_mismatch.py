"""The findings on a sheet that does not match the wires of the build."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import page_checks
import pytest
from crossed import HYPOTHESIS, cross
from page_drawings import block, panel
from test_build import SINGLE, build_text
from test_field_box import FIELD_BOX
from test_grid import erased, lost_lines, without, without_line
from test_shapes import check_grid
from ways import STYLES, WAYS

import ferrule
from ferrule.built import BuiltProject, BuiltSheet
from ferrule.cli import main
from ferrule.findings import Finding
from ferrule.grid import page
from ferrule.grid.cells import Grid
from ferrule.grid.cut import Cut
from ferrule.grid.mismatch import _Words, mismatches
from ferrule.grid.nets import check_pages
from ferrule.grid.page import package
from ferrule.ids import PinId
from ferrule.style import STYLE, Style

EXAMPLES = Path(__file__).parent.parent / "examples"

PANEL = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
with Sheet("Pumps"):
    with power(P, ret=N):
        with wire(LS1.no): load(R1)
        load(R2)
        load(R3)
"""


def _wrong(monkeypatch: pytest.MonkeyPatch, change: Callable[[Grid], Grid]) -> None:
    """Make the package draw each page as *change* returns it, after the last cut."""
    real = page.cut

    def cut(*args, **kwargs) -> Cut:
        found = real(*args, **kwargs)
        return replace(found, pages=tuple(change(each) for each in found.pages))

    monkeypatch.setattr(page, "cut", cut)


def _bare(found: Grid) -> Grid:
    """Return *found* with no line into LS1 and no line on either side of a coil."""
    for pin in ("LS1:13", "R1:A1", "R2:A1", "R3:A1"):
        found = without_line(found, pin, "W")
    for pin in ("R1:A2", "R2:A2", "R3:A2"):
        found = without_line(found, pin, "E")
    return found


def _mismatches(built: BuiltProject, style=STYLE) -> list[Finding]:
    codes = ("page-mismatch", "wire-not-drawn")
    return [f for f in package(built, style).findings if f.code in codes]


def _on_page(label: str, change: Callable[[Grid], Grid]) -> Callable[[Grid], Grid]:
    """Return *change* for the page with *label*, and no change for the other pages."""
    return lambda found: change(found) if found.label == label else found


def _checks(monkeypatch: pytest.MonkeyPatch, change: Callable[[Grid], Grid]) -> None:
    """Make the check read each page as *change* returns it.

    The package can't draw a page whose glyph has no cell, so `_wrong` does
    not take a glyph away.
    """

    def changed(built, sheet, pages, undrawn, draw_spares) -> list[Finding]:
        return mismatches(built, sheet, [change(each) for each in pages], undrawn, draw_spares)

    monkeypatch.setattr(page, "mismatches", changed)


def _without_kind(found: Grid, kind: str, point: str) -> Grid:
    """Return *found* without its one name or arrow of *kind* that stands for *point*."""
    ((at, _),) = [
        (at, cell)
        for at, cell in found.cells.items()
        if cell.glyph is not None
        and found.glyphs[cell.glyph].kind == kind
        and cell.w is not None
        and str(cell.w.point) == point
    ]
    index = found.cells[at].glyph
    assert index is not None
    return without(found, index)


def test_check_warns_of_a_page_without_a_wire(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(PANEL, encoding="utf-8")
    assert main(["check", str(path)]) == 0
    assert "page-mismatch" not in capsys.readouterr().out
    _wrong(monkeypatch, lambda found: without_line(found, "R1:A1", "W"))
    assert main(["check", str(path)]) == 0
    out = capsys.readouterr().out
    assert out.count("page-mismatch") == 1
    assert (
        'sheet 2 "Pumps" does not match the wiring:'
        " the wire from LS1:14 to R1:A1 is not drawn from end to end; " in out
    )
    assert "panel.py:11" in out
    assert "The wire list and the Jumper column of the terminal list are right" in out
    assert main(["check", "--strict", str(path)]) == 1


def test_a_shared_sensor_feed_passes_strict_until_a_line_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(FIELD_BOX, encoding="utf-8")
    assert main(["check", "--strict", str(path)]) == 0
    assert "page-mismatch" not in capsys.readouterr().out
    _wrong(monkeypatch, lambda found: without_line(found, "PLC1:X2", "W"))
    assert main(["check", "--strict", str(path)]) == 1
    out = capsys.readouterr().out
    assert out.count("page-mismatch") == 1
    assert "PLC1:X2" in out and "PX2:BN" not in out


def test_a_sheet_gets_one_warning_that_lists_four_faults_and_counts_the_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = build_text(tmp_path, PANEL, "panel.py")[1]
    _wrong(monkeypatch, _bare)
    (found,) = _mismatches(built)
    assert found.level == "warning"
    assert found.message.endswith(
        ": the line from the name P is not drawn;"
        " the wire from P to LS1:13 is not drawn from end to end;"
        " the wire from P to R2:A1 is not drawn from end to end;"
        " the wire from P to R3:A1 is not drawn from end to end; 9 more"
    )


def test_a_build_with_an_error_gets_no_warning_of_its_sheets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The wire list of such a build is not final, so the warning could not call it right."""
    _wrong(monkeypatch, lambda found: without_line(found, "LS1:13", "W"))
    built = build_text(tmp_path, PANEL, "panel.py")[1]
    assert _mismatches(built)
    text = PANEL.replace("power(P, ret=N)", "power(P)")
    built = build_text(tmp_path, text, "panel.py")[1]
    assert "error" in {f.level for f in built.findings}
    assert _mismatches(built) == []


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("name", ["tumbler", "pump"])
def test_each_page_of_the_examples_matches_the_wiring(name: str, style: str) -> None:
    built = ferrule.build(ferrule.record(EXAMPLES / name / f"{name}.py"))
    assert _mismatches(built, STYLES[style]) == []


# `FU1.pin("2", X)` asks for the wire from LS1:14 to FU1:2, and no page draws it yet.
BESIDE = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    FU1 = Fuse("FU1")
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("Pumps"):
    with power(P, ret=N):
        with wire(LS1.no) as X: load(R1)
        load(R2)
    with power(P): feed(FU1)
FU1.pin("2", X)
"""


@pytest.mark.parametrize(
    "text, line, said",
    [
        (
            # No row draws the coil, so no page would draw the wire of its `.pin(Return, N)` either.
            SINGLE.format(option=", single_phase=True").replace(
                '.pin(Return, N).spare("A1")', '.spare("A1", "A2")'
            ),
            11,
            'sheet 2 "S" does not draw the jumper from OL1:4T2 to C1:5L3',
        ),
        (BESIDE, 14, 'sheet 2 "Pumps" does not draw the wire from LS1:14 to FU1:2'),
    ],
    ids=["jumper", "pin"],
)
def test_a_wire_that_ferrule_does_not_draw_yet_is_an_info(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, line: int, said: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    (found,) = _mismatches(built)
    assert (found.code, found.level) == ("wire-not-drawn", "info")
    assert (found.where.line, found.message) == (line, said)
    assert found.hint is not None
    assert "the wire list has every wire" in found.hint
    assert "report" not in found.hint
    assert main(["check", "--strict", str(path)]) == 0
    assert said in capsys.readouterr().out


GROUNDS = """from ferrule import *
from ferrule.hardware.generic import *
MAIN, FIELD = Location("Main"), Location("Field")
with MAIN:
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    PE = Rail.earth("PE")
    X1 = Strip("X1", G=Terminals([1, 2, "PE"]))
"""
MOTOR = """with FIELD: M1 = Motor("M1").pin(Earth, X1.PE)
with Sheet("S"):
    with power(L1, L2, L3): load(M1)
    with power(PE): feed(X1.PE)
"""
COIL = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1, R2 = (ControlRelay(tag).spare("contact") for tag in ("R1", "R2"))
    TB = Strip("TB", T=Terminals(2, wires=4))
    R3 = ControlRelay("R3").pin("A1", P).pin("A2", N)
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1.no, R3.contact, TB[2]) as X1: load(R1)
with Sheet("T"):
    with power(X1, ret=N): load(R2)
"""
# A row into the earth pin of the motor. It starts at another terminal than the `.pin()`, so the pin
# has two wires, and the page has a line for the wire of the row only.
SECOND = "    with power(PE): feed(X1[1])\n    with power(X1[1]): feed(M1.earth)\n"
# Each case is a drawing with a wire that no page draws, the line of the file that asks for the
# wire, and the message.
ON_NO_PAGE = {
    "no row draws the earth pin": (
        GROUNDS + MOTOR,
        8,
        "no sheet draws the wire from X1:PE to M1:PE",
    ),
    "another row draws the earth pin": (
        GROUNDS + MOTOR + SECOND,
        8,
        'sheet 2 "S" does not draw the wire from X1:PE to M1:PE',
    ),
    "other rows draw the pin and a terminal of a jumpered bank": (
        GROUNDS
        + '    B1 = Strip("B1", G=Bank(2))\n'
        + MOTOR.replace("X1.PE", "B1[1]")
        + "    with power(B1[2]): feed(M1.earth)\n",
        9,
        'sheet 2 "S" does not draw the wire from B1:1 to M1:PE',
    ),
    "a coil on two rails that the page names": (
        COIL,
        8,
        "no sheet draws the wire from P to R3:A1 and the wire from N to R3:A2",
    ),
}


@pytest.mark.parametrize(("case", "style"), cross(ON_NO_PAGE, WAYS))
def test_a_wire_that_no_page_draws_is_named_by_an_info(
    tmp_path: Path, case: tuple[str, int, str], style: Style
) -> None:
    """Issue 458: other wires stood at each end of the wire, or only a name listed it."""
    text, line, said = case
    built = build_text(tmp_path, text, "panel.py")[1]
    assert built.errors == []
    (found,) = _mismatches(built, style)
    assert (found.code, found.level) == ("wire-not-drawn", "info")
    assert (found.where.line, found.message) == (line, said)


FED_BY_PINS = """from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load
class Heater(Device):
    element = Load(("1", "2"), symbol="valve", default=True)
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
with Location("Main"):
    %s
    %s
"""
DRIVE_PINS = 'VFD1 = Drive("VFD1").pin("R/L1", L1).pin("S/L2", L2).pin("T/L3", L3).pin(Earth, PE)'
SUPPLY_PINS = (
    'PS1 = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc")'
    '.pin("L", L1).pin("N", L2).pin(Earth, PE)'
)
# Each case is the device, a load, the outputs that a block starts from, and the line that names
# them.
NO_ROW = {
    "a drive": (
        DRIVE_PINS,
        'Motor("%s").pin(Earth, PE)',
        ("U/T1", "V/T2", "W/T3"),
        'OUT = VFD1.output("T1,T2,T3")',
    ),
    "a supply": (
        SUPPLY_PINS,
        'Heater("%s")',
        ("+", "-"),
        'OUT, OUT0 = PS1.pos("24vdc"), PS1.neg("0vdc")',
    ),
}
Fed = tuple[str, str, tuple[str, ...], str]
SHEETS = {"one sheet": 1, "two sheets": 2}


def _by_pins(tmp_path: Path, case: Fed, sheets: int, named: bool) -> BuiltProject:
    """Return the build of a device that no row feeds, with a block from its outputs on each sheet."""
    device, load, outputs, names = case
    tag = device.split(" = ")[0]
    loads = "; ".join(f"H{i} = {load % f'H{i}'}" for i in range(sheets))
    text = FED_BY_PINS % (device, loads)
    starts = ", ".join(f'{tag}["{pin}"]' for pin in outputs)
    if named:
        text += f"{names}\n"
        starts = names.split(" = ")[0]
    for i in range(sheets):
        text += f'with Sheet("S{i}"):\n    with power({starts}): load(H{i})\n'
    built = build_text(tmp_path, text, "panel.py")[1]
    assert built.errors == []
    return built


@pytest.mark.parametrize(("case", "sheets", "style"), cross(NO_ROW, SHEETS, WAYS))
def test_the_figure_of_a_device_has_the_number_of_each_output(
    tmp_path: Path, case: Fed, sheets: int, style: Style
) -> None:
    """The page printed "VFD1 / 1", and no page said which output has the number 1."""
    built = _by_pins(tmp_path, case, sheets, named=False)
    found = package(built, style)
    assert [f.concise() for f in found.findings if f.code != "page-crowded"] == []
    assert len(found.pages) == sheets + 1
    names = {pin: point.name for point in built.points for pin in point.pins}
    (numbers,) = [
        {pin: names[PinId(device.tag, pin)] for pin in case[2]}
        for device in built.devices
        if device.drawn_as == "block"
    ]
    *rows, devices = found.pages
    (figure,) = devices.figures
    assert set(numbers) <= {terminal.pin for terminal in figure.terminals}
    assert not [f for each in rows for f in each.figures]
    for each in rows:
        # The figure prints the number of each output, and the names on the page have the same ones.
        printed = {g.text.split(" / ")[1] for g in each.placed.grid.glyphs if g.kind == "rail"}
        assert printed == set(numbers.values())
    assert page_checks.figure_faults(built, found, style) == []


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_a_supply_that_two_sheets_name_has_one_figure(tmp_path: Path, style: Style) -> None:
    """One sheet draws the supply's input, and the other prints the numbers of its outputs."""
    text = (
        "from ferrule import *\nfrom ferrule.hardware.generic import *\n"
        'L, N = Rail.supply("L", neutral="N", volts="120vac")\nPE = Rail.earth("PE")\n'
        'with Location("Main"):\n'
        '    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)\n'
        '    FU1 = Fuse("FU1", amps=2)\n'
        '    LS = [LimitSwitch(f"LS{i}") for i in range(12)]\n'
        '    R = [ControlRelay(f"R{i}").spare("contact") for i in range(12)]\n'
        'with Sheet("Power"):\n    with power(L, ret=N): load(PS1)\n'
        "    with power(PS1.pos), wire(FU1) as F24: ...\n"
        'with Sheet("Control"):\n    with power(F24, ret=PS1.neg):\n'
        "        for i in range(12):\n            with wire(LS[i].no): load(R[i])\n"
    )
    built = build_text(tmp_path, text, "panel.py")[1]
    assert built.errors == []
    found = package(built, style)
    assert [len(page.figures) for page in found.pages] == [0, 0, 1]
    assert found.findings == ()


@pytest.mark.parametrize(("case", "sheets", "style"), cross(NO_ROW, SHEETS, WAYS))
def test_a_device_that_no_row_feeds_has_a_figure(
    tmp_path: Path, case: Fed, sheets: int, style: Style
) -> None:
    """The rows start at the names of its outputs, and rails feed it."""
    built = _by_pins(tmp_path, case, sheets, named=True)
    found = package(built, style)
    assert [f.concise() for f in found.findings if f.code != "page-crowded"] == []
    assert [len(each.figures) for each in found.pages] == [0] * sheets + [1]
    (figure,) = found.pages[-1].figures
    (device,) = [each for each in built.devices if each.drawn_as == "block"]
    assert {terminal.pin for terminal in figure.terminals} == set(device.points)
    assert page_checks.package_faults(built, found, style) == []


def test_an_info_names_a_few_wires_and_counts_the_others(tmp_path: Path) -> None:
    coils = "\n    ".join(
        f'T{i} = ControlRelay("T{i}").pin("A1", P).pin("A2", N)' for i in range(4)
    )
    text = COIL.replace('R3 = ControlRelay("R3").pin("A1", P).pin("A2", N)', coils)
    text = text.replace("R3.contact", ", ".join(f"T{i}.contact" for i in range(4)))
    (found,) = _mismatches(build_text(tmp_path, text, "panel.py")[1])
    assert found.message.endswith("the wire from P to T1:A1 and 5 others")
    assert found.hint is not None
    assert "write it as a row in place of the .pin()" in found.hint


def test_the_info_of_contacts_after_a_return_pin_names_the_load(tmp_path: Path) -> None:
    """Issue 229: no row names the point between the two contacts, so no arrow can stand there."""
    text = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    LS1, LT1 = LimitSwitch("LS1"), PilotLight("LT1")
    R1, R2 = ControlRelay("R1"), ControlRelay("R2")
LT1.pin("X2", And(R1.contact, R2.contact, N))
with Sheet("S"):
    with power(P, ret=N):
        load(R2)
        with wire(LS1.no) as X:
            load(R1)
"""
    built = build_text(tmp_path, text + 'LT1.pin("X1", X)\n', "panel.py")[1]
    assert built.errors == []
    (found,) = _mismatches(built)
    assert (found.code, found.where.line) == ("wire-not-drawn", 7)
    assert found.message == (
        "no sheet draws the wire from LT1:X2 to R1:13, the wire from R1:14 to R2:13"
        " and the wire from N to R2:14"
    )
    assert found.hint is not None
    assert found.hint.endswith(
        "To draw the contacts that the .pin() of LT1 names, keep that .pin() and end a row at LT1"
    )
    # The page draws every wire once the user does what the hint says.
    built = build_text(tmp_path, text + "            load(LT1)\n", "panel.py")[1]
    assert built.errors == []
    assert _mismatches(built) == []


def test_the_info_names_no_row_for_the_contacts_after_the_return_pin_of_a_sensor(
    tmp_path: Path,
) -> None:
    """A row can't end at a sensor, so the hint can't ask for one."""
    text = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    LS1, PX1 = LimitSwitch("LS1"), Sensor("PX1")
    R1, R2 = ControlRelay("R1"), ControlRelay("R2")
PX1.pin("BN", P).pin("BU", And(R1.contact, R2.contact, N))
with Sheet("S"):
    with power(P, ret=N):
        load(R2)
        with wire(LS1.no) as X:
            load(R1)
PX1.pin("BK", X)
"""
    built = build_text(tmp_path, text, "panel.py")[1]
    assert built.errors == []
    (found,) = _mismatches(built)
    assert found.code == "wire-not-drawn" and "from R1:14 to R2:13" in found.message
    assert found.hint is not None and "PX1" not in found.hint


# The rows of the first sheet and of the second sheet, and the sheet that names the wire.
SPLIT = {
    "the bar": (("X1.PE",), ("M1", "M1.earth"), '3 "T"'),
    "the bar and the motor": (("X1.PE", "M1"), ("M1.earth",), '3 "T"'),
    "the earth pin": (("M1.earth",), ("M1", "X1.PE"), '2 "S"'),
    "the earth pin and the motor": (("M1.earth", "M1"), ("X1.PE",), '2 "S"'),
}


@pytest.mark.parametrize(("case", "style"), cross(SPLIT, WAYS))
def test_a_fault_that_follows_from_an_undrawn_wire_gives_no_warning(
    tmp_path: Path, case: tuple[tuple[str, ...], tuple[str, ...], str], style: Style
) -> None:
    """The check asked the sheet of the earth pin for the symbol of X1:PE, which the other sheet draws."""
    first, second, sheet = case
    text = GROUNDS + 'with FIELD: M1 = Motor("M1").pin(Earth, X1.PE)\n'
    for title, ends in (("S", first), ("T", second)):
        text += f'with Sheet("{title}"):\n'
        for end in ends:
            rows = {"M1": "    with power(L1, L2, L3): load(M1)\n", "M1.earth": SECOND}
            text += rows.get(end, f"    with power(PE): feed({end})\n")
    built = build_text(tmp_path, text, "panel.py")[1]
    assert built.errors == []
    # The earth pin has two feeds. The check has to find these faults without knowing that.
    (found,) = _mismatches(replace(built, fed_twice=[]), style)
    assert (found.code, found.message) == (
        "wire-not-drawn",
        f"sheet {sheet} does not draw the wire from X1:PE to M1:PE",
    )


def test_a_fault_beside_an_undrawn_wire_still_gives_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The line to the earth pin has nothing to do with the wire that no page draws."""
    text = GROUNDS + MOTOR + SECOND
    built = build_text(tmp_path, text, "panel.py")[1]
    _wrong(monkeypatch, lambda found: without_line(found, "X1:PE", "W"))
    warning, info = _mismatches(built)
    assert (warning.level, info.level) == ("warning", "info")
    assert "the wire from PE to X1:PE is not drawn from end to end" in warning.message


TWO_SHEETS = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")
    R1, R2, R3 = (ControlRelay(f"R{i}").spare("contact") for i in (1, 2, 3))
    TB = Strip("TB", T=Terminals(4, wires=4))
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1.no%s) as X1: load(R1)
        with wire(LS2.no%s) as X2: load(R2)
with Sheet("Two"):
    with power(%s, ret=N):
        with wire(Or(X1, X2)): load(R3)
"""
# The terminal that each row of the first sheet ends at, and the source of the second sheet.
NAMED_APART = {
    "a terminal in the first row": (", TB[1]", "", "X2"),
    "a terminal in the second row": ("", ", TB[1]", "X2"),
    "a terminal in both rows": (", TB[1]", ", TB[2]", "X2"),
    "a block from the row of the terminal": (", TB[1]", "", "X1"),
    "a block from a rail": (", TB[1]", "", "P"),
}


def _matches(tmp_path: Path, text: str, style: Style) -> None:
    """Assert that *text* builds with no error and that its pages in *style* match the wiring."""
    built = build_text(tmp_path, text, "panel.py")[1]
    assert built.errors == []
    assert _mismatches(built, style) == []
    check_grid(text, style)


# The rows of the second sheet, when a block starts at X1 and a header names X1 and X2.
BOTH_NAMED = {
    "in the block": "    with power(X1, ret=N):\n        with wire(Or(X2, X1)): load(R3)\n        load(R4)\n",
    "in another block": (
        "    with power(P, ret=N):\n        with wire(Or(X2, X1)): load(R3)\n"
        "    with power(X1, ret=N): load(R4)\n"
    ),
    "a return": (
        "    with power(P, ret=N):\n        with wire(Or(X2, X1)): load(R3)\n"
        "    with power(P, ret=X1): load(R4)\n"
    ),
    "on a third sheet": (
        "    with power(P, ret=N):\n        with wire(Or(X2, X1)): load(R3)\n"
        'with Sheet("Three"):\n    with power(X1, ret=N): load(R4)\n'
    ),
}
ENDS = {"the other row": ("", ", TB[2]"), "both rows": (", TB[1]", ", TB[2]")}


@pytest.mark.parametrize(("rows", "ends", "style"), cross(BOTH_NAMED, ENDS, WAYS))
def test_a_block_from_one_name_asks_only_for_the_terminal_of_its_own_row(
    tmp_path: Path, rows: str, ends: tuple[str, str], style: Style
) -> None:
    """The check asked the second sheet for TB:2, where only the row of X2 ends."""
    first, _, _ = (TWO_SHEETS % (*ends, "P")).partition('with Sheet("Two"):\n')
    first = first.replace("R1, R2, R3 =", "R1, R2, R3, R4 =").replace("(1, 2, 3)", "(1, 2, 3, 4)")
    _matches(tmp_path, f'{first}with Sheet("Two"):\n{rows}', style)


@pytest.mark.parametrize(("ends", "style"), cross(NAMED_APART, WAYS))
def test_a_name_in_a_header_stands_for_the_terminal_on_another_sheet(
    tmp_path: Path, ends: tuple[str, str, str], style: Style
) -> None:
    """Point 1 of issue 473: the check asked the second sheet for the symbol of TB:1."""
    _matches(tmp_path, TWO_SHEETS % ends, style)


BANK_APART = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    LS1, LS2, LS3 = LimitSwitch("LS1"), LimitSwitch("LS2"), LimitSwitch("LS3")
    R1, R2, R3, R4 = (ControlRelay(f"R{i}").spare("contact") for i in (1, 2, 3, 4))
    TB = Strip("TB", T=Bank(4))
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1.no%s) as X1: load(R1)
        with wire(LS3.no, TB[3]): load(R4)
with Sheet("Two"):
    with power(P, ret=N):
        with wire(LS2.no, TB[2]) as X2: load(R2)
        with wire(Or(X2, X1)): load(R3)
"""
# What the row of X1 has after the switch.
SAME_BANK = {"the row of X1 ends at a switch": "", "the row of X1 ends at a terminal": ", TB[1]"}


@pytest.mark.parametrize(("end", "style"), cross(SAME_BANK, WAYS))
def test_a_name_stands_for_a_terminal_of_a_bank_that_the_sheet_uses_elsewhere(
    tmp_path: Path, end: str, style: Style
) -> None:
    """The check took TB:3, which the sheet draws, for another terminal of the same bank."""
    built = build_text(tmp_path, BANK_APART % end, "panel.py")[1]
    assert built.errors == []
    assert _mismatches(built, style) == []


def test_a_block_that_starts_at_a_terminal_by_name_still_asks_for_its_symbol(
    tmp_path: Path,
) -> None:
    """The line of the block leaves TB:1, so the page draws the terminal under the arrow."""
    text = TWO_SHEETS % (", TB[1]", "", "X1")
    text = text.replace("        with wire(Or(X1, X2)): load(R3)", "        load(R3)")
    built = build_text(tmp_path, text, "panel.py")[1]
    sheet = built.sheets[1]
    (found,) = _final(built, "us")(sheet)
    assert check_pages([found], built, sheet) == []
    (index,) = [i for i, g in enumerate(found.glyphs) if g.symbol == "terminal"]
    assert "undrawn" in {f.kind for f in check_pages([without(found, index)], built, sheet)}


def test_a_sheet_with_another_fault_too_gets_a_warning_and_an_info(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = build_text(tmp_path, BESIDE, "panel.py")[1]
    _wrong(monkeypatch, lambda found: without_line(found, "R2:A1", "W"))
    warning, info = _mismatches(built)
    assert (warning.level, info.level) == ("warning", "info")
    assert warning.message == (
        'sheet 2 "Pumps" does not match the wiring:'
        " the wire from P to R2:A1 is not drawn from end to end"
    )
    assert info.message == 'sheet 2 "Pumps" does not draw the wire from LS1:14 to FU1:2'


def test_a_return_wire_that_the_page_leaves_out_is_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only a `.pin()` asks for the wire, but a page draws the Return pin of a load."""
    text = PANEL.replace("power(P, ret=N)", "power(P)")
    for tag in ("R1", "R2", "R3"):
        text = text.replace(f'("{tag}")', f'("{tag}").pin(Return, N)')
    built = build_text(tmp_path, text, "panel.py")[1]
    wires = {str(wire.id): wire for wire in built.wires}
    assert wires["N>R2:A2"].sheet is None
    assert _mismatches(built) == []
    _wrong(monkeypatch, lambda found: without_line(found, "R2:A2", "E"))
    assert [f.level for f in _mismatches(built)] == ["warning"]
    # Also when no port of the page lists the wire.
    lost = {wires["N>R2:A2"].id: {PinId("R2", "A2")}}
    monkeypatch.setattr(page, "undrawn_ends", lambda *_: lost)
    assert [f.level for f in _mismatches(built)] == ["warning"]


LONG = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS = [LimitSwitch(f"LS{n}") for n in range(2, 50)]
    R = [ControlRelay(f"R{n}").spare("contact") for n in range(2, 50)]
with Sheet("A"):
    with power(P, ret=N):
        with wire(LS1.no) as X:
            for s, r in zip(LS, R):
                with wire(s.no): load(r)
"""


# One row over three pages. The wire from the last contact to R1:A1 runs back over them.
WIDE = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    LS = [LimitSwitch(f"LS{n}").no for n in range(1, 41)]
    R1 = ControlRelay("R1").spare("contact")
with Sheet("A"):
    with power(P, ret=N):
        with wire(*LS): load(R1)
"""


def test_a_sheet_of_several_pages_gets_one_warning_that_lists_its_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every wire of the sheet goes through the line from P, and most end on another page."""
    built = build_text(tmp_path, panel(block(1, 30)), "panel.py")[1]
    labels = [p.label for p in package(built).pages]
    assert labels[:2] == ["2", "2.1"]
    _checks(monkeypatch, _on_page("2", lambda found: _without_kind(found, "onward", "P")))
    (found,) = _mismatches(built)
    title = package(built).pages[0].placed.grid.title
    assert found.message.startswith(
        f'sheet 2 "{title}" (pages 2 to {labels[-1]}) does not match the wiring: the wire from '
    )
    assert "ferrule drew the sheet wrong" in str(found.hint)


def test_a_fault_does_not_hide_a_fault_on_another_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The line of P is lost at the page cut, and LS1:13 has no line before it."""
    built = build_text(tmp_path, panel(block(1, 30)), "panel.py")[1]
    (sheet,) = built.sheets
    pages = [p.placed.grid for p in package(built).pages]

    def faults(*change: Callable[[Sequence[Grid]], Sequence[Grid]]) -> int:
        found: Sequence[Grid] = pages
        for each in change:
            found = each(found)
        (warning,) = mismatches(built, sheet, found)
        *said, last = warning.message.split("; ")
        assert len(said) == 4
        return len(said) + int(last.removesuffix(" more"))

    def name(found: Sequence[Grid]) -> Sequence[Grid]:
        return [found[0], _without_kind(found[1], "from", "P"), *found[2:]]

    def line(found: Sequence[Grid]) -> Sequence[Grid]:
        return [without_line(found[0], "LS1:13", "W"), *found[1:]]

    assert faults(name, line) > faults(name)


def _final(built: BuiltProject, style: str) -> Callable[[BuiltSheet], Sequence[Grid]]:
    """Return a function that returns the final pages of a sheet of *built*."""
    pages = package(built, STYLES[style]).pages
    return lambda sheet: [p.placed.grid for p in pages if p.number == sheet.number]


def _clauses(pages: Sequence[Grid], built: BuiltProject, sheet: BuiltSheet) -> list[str]:
    """Return the clause of each fault of *pages*, also of those that a warning only counts."""
    words = _Words(built)
    return [words.say(fault) for fault in check_pages(pages, built, sheet)]


def _warns(pages: Sequence[Grid], built: BuiltProject, sheet: BuiltSheet) -> bool:
    """Say whether the sheet of *pages* gets a warning. No clause of a fault may name None."""
    assert not any("None" in clause for clause in _clauses(pages, built, sheet))
    found = [f for f in mismatches(built, sheet, pages) if f.level == "warning"]
    assert len(found) < 2
    return bool(found)


REVERSING = """from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    OL1 = Overload("OL1").spare("95", "96", "97", "98")
    F = Contactor("F").mount(OL1).spare("A1", "A2")
    V = Contactor("V").spare("A1", "A2")
    M1 = Motor("M1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(Or(F, V), OL1): load(M1)
"""
# The mounted block starts a row of its own, so no row asks for a line from C1 to B1.
MOUNTED_START = """from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Attach, Pin
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    class Block(Device):
        a, b, c = Pin("a"), Pin("b"), Pin("c")
        top = Attach("a", "b", "c", kind="iec-3p-load", plug=True)
    B1 = Block("B1")
    C1 = Contactor("C1").mount(B1).spare("coil")
    M1 = Motor("M1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3): feed(C1.poles)
    with power(B1["a", "b", "c"]): load(M1)
"""
ONE_SCREW = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    TB = Strip("TB", T=Terminals(1, wires=4))
with Sheet("A"):
    with power(P, ret=N):
        with wire(TB[1]) as Z1: load(R1)
with Sheet("B"):
    with power(Z1, ret=N): load(R2)
"""


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("pole, pins", [("1L1", "F:2T1"), ("3L2", "F:4T2"), ("5L3", "F:6T3")])
def test_a_missing_line_from_a_contactor_to_its_overload_is_a_fault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pole: str, pins: str, style: str
) -> None:
    """The wire from V ends on the same pin, and it does not stand for the mounting."""
    built = build_text(tmp_path, REVERSING, "panel.py")[1]
    assert _mismatches(built, STYLES[style]) == []
    _wrong(monkeypatch, lambda found: without_line(found, f"OL1:{pole}", "W"))
    (found,) = _mismatches(built, STYLES[style])
    assert found.level == "warning"
    assert f"the line between {pins} and OL1:{pole} is not drawn" in found.message


@pytest.mark.parametrize("text", [REVERSING, MOUNTED_START, ONE_SCREW])
def test_the_check_reports_each_lost_line(tmp_path: Path, text: str) -> None:
    assert lost_lines(build_text(tmp_path, text, "panel.py")[1]) == []


def test_a_row_that_starts_at_a_mounted_block_has_no_fault(tmp_path: Path) -> None:
    built = build_text(tmp_path, MOUNTED_START, "panel.py")[1]
    assert ("C1:2T1", "B1:a") in {(str(one), str(two)) for one, two in built.ties}
    assert "error" not in {f.level for f in built.findings}
    assert _mismatches(built) == []


@pytest.mark.parametrize("style", STYLES)
def test_a_missing_line_out_of_a_terminal_is_a_fault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, style: str
) -> None:
    """The arrow Z1 stands after TB:1 on the point of TB:1."""
    built = build_text(tmp_path, ONE_SCREW, "panel.py")[1]
    assert _mismatches(built, STYLES[style]) == []
    _wrong(monkeypatch, _on_page("2", lambda found: without_line(found, "TB:1", "E")))
    (found,) = _mismatches(built, STYLES[style])
    assert found.message.startswith('sheet 2 "A" does not match the wiring: ')
    assert "TB:1" in found.message


BANK = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    TB = Strip("TB", A=Bank(4))
with Sheet("A"):
    with power(P, ret=N):
        with wire(TB.A, LS1.no): load(R1)
with Sheet("B"):
    with power(P, ret=N):
        with wire(TB.A, LS2.no): load(R2)
"""


@pytest.mark.parametrize("style", STYLES)
def test_a_sheet_that_enters_a_bank_past_its_feed_matches_the_wiring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, style: str
) -> None:
    """Sheet 2 draws the wire from P to TB:1, and sheet 3 draws a line from P to TB:2."""
    built = build_text(tmp_path, BANK, "panel.py")[1]
    assert _mismatches(built, STYLES[style]) == []
    _wrong(monkeypatch, _on_page("3", lambda found: without_line(found, "TB:2", "W")))
    (found,) = _mismatches(built, STYLES[style])
    assert found.message.startswith('sheet 3 "B" does not match the wiring: ')
    assert "what feeds TB:2 is not drawn" in found.message


# The wires behind LS1 go from coil to coil, and the page draws each from LS1:14.
CHAIN = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R = [ControlRelay(f"R{n}").spare("contact") for n in range(1, 6)]
with Sheet("A"):
    with power(P, ret=N):
        with wire(LS1.no), chain():
            for r in R:
                load(r)
"""


# The rows draw the line of LS3 to LS1:14, and its wire ends at LS2:14.
OR_OF_THREE = CHAIN.replace("wire(LS1.no), chain()", "wire(Or(LS1.no, LS2.no, LS3.no))").replace(
    "    R = [", '    LS2, LS3 = LimitSwitch("LS2"), LimitSwitch("LS3")\n    R = ['
)


def test_a_wire_has_the_ends_that_the_wire_list_gives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = build_text(tmp_path, OR_OF_THREE, "panel.py")[1]
    (wire,) = (w for w in built.wires if w.drawn and w.drawn != (w.start, w.end))
    assert wire.drawn is not None
    assert list(map(str, wire.drawn)) == ["LS3:14", "LS1:14"]
    _wrong(monkeypatch, lambda found: without_line(found, "LS3:14", "E"))
    (found,) = _mismatches(built)
    assert "the wire from LS3:14 to LS2:14 is not drawn" in found.message


def test_a_clause_denies_no_wire_of_a_chain(tmp_path: Path) -> None:
    """Without the line out of LS1:14, a line still joins the coils, as their wires do."""
    built = build_text(tmp_path, CHAIN, "panel.py")[1]
    (sheet,) = built.sheets
    (found,) = (p.placed.grid for p in package(built).pages)
    said = _clauses([without_line(found, "LS1:14", "E")], built, sheet)
    assert set(said) == {
        "the wire from LS1:14 to R1:A1 is not drawn from end to end",
        "no line leads on from LS1:14",
    }


# P is at the start of the first and of the third block, with one name in each.
TWO_NAMES = """from ferrule import *
from ferrule.hardware.generic import *
P, N, P2, N2 = Rail.supply("P", "N", "P2", "N2")
with Location("Main"):
    LS = [LimitSwitch(f"LS{n}") for n in range(1, 5)]
    R = [ControlRelay(f"R{n}").spare("contact") for n in range(1, 5)]
with Sheet("A"):
    with power(P, ret=N):
        with wire(LS[0].no): load(R[0])
        with wire(LS[1].no): load(R[1])
    with power(P2, ret=N2): load(R[2])
    with power(P, ret=N):
        with wire(LS[3].no): load(R[3])
"""


def test_a_loose_line_is_not_at_a_pin_whose_line_is_right(tmp_path: Path) -> None:
    built = build_text(tmp_path, TWO_NAMES, "panel.py")[1]
    (sheet,) = built.sheets
    (found,) = (p.placed.grid for p in package(built).pages)
    coil = next(at for at, cell in found.cells.items() if cell.w and str(cell.w.pin) == "R3:A1")
    seen = set()
    for at in [at for at, cell in found.cells.items() if cell.token == "wire"]:
        cells = {key: cell for key, cell in found.cells.items() if key != at}
        for clause in _clauses([replace(found, cells=cells)], built, sheet):
            if clause.startswith("a line at ") and at[0] != coil[0]:
                # The pin is in the block that lost the cell. R3 stands between the two blocks.
                first = any(f" {tag}:" in clause for tag in ("LS1", "LS2", "R1", "R2"))
                assert first == (at[0] < coil[0]) or " N " in clause or " P " in clause, clause
                seen.add(first)
    assert seen == {True, False}


# Two sources feed the overload, so the page draws it at the end of each row.
TWICE = """from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
G1, G2, G3 = Rail.supply("G1", "G2", "G3")
with Location("Main"):
    F = Contactor("F").spare("A1", "A2")
    V = Contactor("V").spare("A1", "A2")
    OL1 = Overload("OL1").spare("95", "96", "97", "98")
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(F): feed(OL1.poles)
    with power(G1, G2, G3):
        with wire(V): feed(OL1.poles)
"""


def test_a_part_that_is_drawn_once_of_two_times_is_not_called_undrawn(tmp_path: Path) -> None:
    built = build_text(tmp_path, TWICE, "panel.py")[1]
    (sheet,) = built.sheets
    (found,) = (p.placed.grid for p in package(built).pages)
    index = next(i for i, g in enumerate(found.glyphs) if g.device == "OL1")
    said = _clauses([without(found, index)], built, sheet)
    assert "OL1.poles is not drawn in every place where a row names it" in said
    assert "OL1.poles is not drawn" not in said


def test_a_name_that_lost_its_line_is_said_to_have_none(tmp_path: Path) -> None:
    text = PANEL.replace("with wire(LS1.no): load(R1)", "with wire(LS1.no) as X1: load(R1)")
    text += "    with power(X1, ret=N): load(R4)\n"
    text = text.replace("    R3 = ", '    R4 = ControlRelay("R4").spare("contact")\n    R3 = ')
    built = build_text(tmp_path, text, "panel.py")[1]
    (sheet,) = built.sheets
    (found,) = (p.placed.grid for p in package(built).pages)
    assert _clauses([found], built, sheet) == []
    (at,) = [
        at
        for at, cell in found.cells.items()
        if cell.glyph is not None and found.glyphs[cell.glyph].text == "X1" and cell.sides == "W"
    ]
    said = _clauses(erased([found], [(0, at, "W")]), built, sheet)
    assert "no line leads to the name X1" in said


@pytest.mark.parametrize("tag", ["LS1", "R1.coil"])
def test_a_part_that_the_page_leaves_out_comes_first_without_its_pins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tag: str
) -> None:
    built = build_text(tmp_path, PANEL, "panel.py")[1]

    def change(found: Grid) -> Grid:
        (index,) = [
            i
            for i, g in enumerate(found.glyphs)
            if g.device == tag.split(".")[0] and g.kind in ("part", "end")
        ]
        return without(found, index)

    _checks(monkeypatch, change)
    (found,) = _mismatches(built)
    start = f'sheet 2 "Pumps" does not match the wiring: {tag} is not drawn; the wire from '
    assert found.message.startswith(start)


def test_the_warning_has_the_name_that_the_drawing_gives_to_a_point(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = build_text(tmp_path, ONE_SCREW, "panel.py")[1]
    _checks(monkeypatch, _on_page("2", lambda found: _without_kind(found, "arrow", "P")))
    (found,) = _mismatches(built)
    assert found.message == 'sheet 2 "A" does not match the wiring: the arrow of Z1 is not drawn'


# The line from P to R1:A1 at the foot runs past every row, over two page cuts.
PAST = LONG.replace(
    "range(2, 50)]\nwith", 'range(2, 50)]\n    R1 = ControlRelay("R1").spare("contact")\nwith'
)
PAST += "        load(R1)\n"


def test_a_line_to_one_pin_does_not_stand_for_another_wire(tmp_path: Path) -> None:
    """Without the arrow of P on page 2, the line to R1:A1 starts at no pin and no name."""
    built = build_text(tmp_path, PAST, "panel.py")[1]
    (sheet,) = built.sheets
    pages = [p.placed.grid for p in package(built).pages]
    pages[0] = _without_kind(pages[0], "onward", "P")
    said = _clauses(pages, built, sheet)
    assert "the line at R1:A1 runs to no other pin" in said
    assert not any("stands for" in clause for clause in said)


def test_a_port_that_names_another_wire_has_a_text_of_its_own(tmp_path: Path) -> None:
    built = build_text(tmp_path, PANEL, "panel.py")[1]
    (sheet,) = built.sheets
    (found,) = (p.placed.grid for p in package(built).pages)
    ((at, cell),) = [(at, c) for at, c in found.cells.items() if c.w and str(c.w.pin) == "R1:A1"]
    ((_, other),) = [(at, c) for at, c in found.cells.items() if c.w and str(c.w.pin) == "R2:A1"]
    assert cell.w is not None and other.w is not None
    port = replace(cell.w, wire=other.w.wire)
    swapped = replace(found, cells={**found.cells, at: replace(cell, w=port)})
    assert "the line at R1:A1 is drawn for the wrong wire, or for none" in _clauses(
        [swapped], built, sheet
    )


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize(
    "text",
    [
        PANEL,
        REVERSING,
        ONE_SCREW,
        panel(block(1, 30)),
        WIDE,
        *(pytest.param(text, marks=HYPOTHESIS) for text in (LONG, PAST)),
    ],
    ids=["panel", "reversing", "one screw", "two pages", "wide", "long", "past"],
)
def test_the_sheet_warns_of_each_line_lost_from_its_final_pages(
    tmp_path: Path, text: str, style: str
) -> None:
    built = build_text(tmp_path, text, "panel.py")[1]
    assert lost_lines(built, _final(built, style), _warns) == []


@pytest.mark.parametrize("name", ["tumbler", "pump"])
def test_the_sheet_warns_of_each_line_lost_from_the_final_pages_of_an_example(name: str) -> None:
    built = ferrule.build(ferrule.record(EXAMPLES / name / f"{name}.py"))
    assert lost_lines(built, _final(built, "us"), _warns) == []


# A transformer of the user's own, whose secondary is one part with both pins. The field is the
# rest of the row of T1.
SECONDARY = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import *

class Tx(Device):
    groundable = True
    primary = Load("H1", Return("H2"), symbol="coil", default=True)
    secondary = Source("X1", "X2")

class Heater(Device):
    element = Load("A1", "A2", symbol="coil", default=True)

P, N = Rail.supply("P", "N")
PE = Rail.earth("PE")
with Location("Main"):
    T1 = Tx("T1")%s
    HTR1 = Heater("HTR1")
    R1 = ControlRelay("R1").spare("contact")
with Sheet("S"):
    with power(P, ret=N): load(T1)
"""
SECONDARIES = {
    "the page draws the pin": "    with power(T1.secondary): load(HTR1)\n",
    "the page draws no cell of the pin": '    with power(T1["X1"], ret=T1["X2"]): load(R1)\n',
}


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize("rows", SECONDARIES.values(), ids=SECONDARIES)
def test_a_ground_wire_that_a_pin_of_a_supply_asks_for_has_the_row_in_its_hint(
    rows: str, style: Style, tmp_path: Path
) -> None:
    """Point 2 of issue 456: the warning asked the user to report the page, and gave no row."""
    unused = "HTR1" if "HTR1" not in rows else "R1"
    head = "".join(
        line for line in SECONDARY.splitlines(True) if not line.startswith(f"    {unused} = ")
    )
    built = build_text(tmp_path, head % '.pin("X2", PE)' + rows, "panel.py")[1]
    assert not [f for f in built.findings if f.level != "info"]
    (warning,) = [f for f in package(built, style).findings if f.level != "info"]
    assert (warning.code, warning.level) == ("earth-not-drawn", "warning")
    assert "PE" in warning.problem and "X2" in warning.problem
    assert "write a row from pin X2 of T1 that ends with feed() on the rail PE" in warning.hint
    # The page with the row of the hint draws the wire, and has no finding.
    row = 'with power(T1["X2"]): feed(PE)'
    built = build_text(tmp_path, head % "" + rows + f"    {row}\n", "panel.py")[1]
    assert not [f for f in package(built, style).findings if f.level != "info"]
