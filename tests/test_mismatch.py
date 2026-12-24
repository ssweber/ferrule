"""The findings on a sheet that does not match the wires of the build."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from crossed import HYPOTHESIS
from page_drawings import block, panel
from test_build import SINGLE, build_text
from test_field_box import FIELD_BOX
from test_grid import erased, lost_lines, without, without_line
from ways import STYLES, WAYS

import ferrule
from ferrule.built import BuiltProject, BuiltSheet
from ferrule.cli import main
from ferrule.findings import Finding
from ferrule.grid import page
from ferrule.grid.cells import Grid
from ferrule.grid.cut import Cut
from ferrule.grid.mismatch import _not_drawn_yet, _Words, mismatches
from ferrule.grid.nets import check_pages
from ferrule.grid.page import package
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
        with wire(LS1): load(R1)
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

    def changed(built, sheet, pages) -> list[Finding]:
        return mismatches(built, sheet, [change(each) for each in pages])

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
        ": the wire from P to LS1:13 is not drawn from end to end;"
        " the wire from P to R2:A1 is not drawn from end to end;"
        " the wire from P to R3:A1 is not drawn from end to end;"
        " the wire from N to R1:A2 is not drawn from end to end; 8 more"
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
        with wire(LS1) as X: load(R1)
        load(R2)
    with power(P): feed(FU1)
FU1.pin("2", X)
"""


@pytest.mark.parametrize(
    "text, line, said",
    [
        (
            SINGLE.format(option=", single_phase=True"),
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
    # Also when no pin and no name of the page carries the wire.
    assert wires["N>R2:A2"].id not in _not_drawn_yet(built, ())


LONG = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS = [LimitSwitch(f"LS{n}") for n in range(2, 50)]
    R = [ControlRelay(f"R{n}").spare("contact") for n in range(2, 50)]
with Sheet("A"):
    with power(P, ret=N):
        with wire(LS1) as X:
            for s, r in zip(LS, R):
                with wire(s): load(r)
"""


# One row over three pages. The wire from the last contact to R1:A1 runs back over them.
WIDE = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    LS = [LimitSwitch(f"LS{n}") for n in range(1, 41)]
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
        with wire(TB.A, LS1): load(R1)
with Sheet("B"):
    with power(P, ret=N):
        with wire(TB.A, LS2): load(R2)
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
        with wire(LS1):
            for r in R:
                load(r)
"""


def test_a_wire_has_the_ends_that_the_wire_list_gives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = build_text(tmp_path, CHAIN, "panel.py")[1]
    wire = next(w for w in built.wires if w.drawn and w.drawn != (w.start, w.end))
    assert wire.drawn is not None
    assert "LS1:14" in map(str, wire.drawn)
    pin = next(str(end) for end in wire.drawn if str(end) != "LS1:14")
    _wrong(monkeypatch, lambda found: without_line(found, pin, "W"))
    (found,) = _mismatches(built)
    assert f"the wire from {wire.start} to {wire.end} is not drawn" in found.message


def test_a_clause_denies_no_wire_of_a_chain(tmp_path: Path) -> None:
    """Without the line out of LS1:14, a line still joins the coils, as their wires do."""
    built = build_text(tmp_path, CHAIN, "panel.py")[1]
    (sheet,) = built.sheets
    (found,) = (p.placed.grid for p in package(built).pages)
    said = _clauses([without_line(found, "LS1:14", "E")], built, sheet)
    (joined,) = [clause for clause in said if clause.startswith("the line that joins ")]
    assert joined.endswith(" runs to no other pin")


# P is at the start of the first and of the third block, with one name in each.
TWO_NAMES = """from ferrule import *
from ferrule.hardware.generic import *
P, N, P2, N2 = Rail.supply("P", "N", "P2", "N2")
with Location("Main"):
    LS = [LimitSwitch(f"LS{n}") for n in range(1, 5)]
    R = [ControlRelay(f"R{n}").spare("contact") for n in range(1, 5)]
with Sheet("A"):
    with power(P, ret=N):
        with wire(LS[0]): load(R[0])
        with wire(LS[1]): load(R[1])
    with power(P2, ret=N2): load(R[2])
    with power(P, ret=N):
        with wire(LS[3]): load(R[3])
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


TWICE = """from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
with Location("Main"):
    F = Contactor("F").spare("A1", "A2")
    V = Contactor("V").spare("A1", "A2")
    OL1 = Overload("OL1").spare("95", "96", "97", "98")
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(F): feed(OL1.poles)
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
    text = PANEL.replace("with wire(LS1): load(R1)", "with wire(LS1) as X1: load(R1)")
    text += "    with power(X1):\n        with power(P, ret=N): load(R4)\n"
    text = text.replace("    R3 = ", '    R4 = ControlRelay("R4").spare("contact")\n    R3 = ')
    built = build_text(tmp_path, text, "panel.py")[1]
    (sheet,) = built.sheets
    (found,) = (p.placed.grid for p in package(built).pages)
    assert _clauses([found], built, sheet) == []
    (at,) = [
        at
        for at, cell in found.cells.items()
        if cell.glyph is not None and found.glyphs[cell.glyph].text == "X1"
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
