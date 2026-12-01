"""The build: findings on Tumbler, each check with file:line and a fix, and the lock.

Most cases change Tumbler's text, as tests/test_findings.py does, and build
the copy in a temporary folder, so that its lock is written there.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import ferrule
from ferrule import BuiltProject, Finding
from ferrule.cli import main

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"


def edit(text: str, line: int, old: str, new: str) -> str:
    """Return *text* with *old* replaced by *new* on *line* (1-based)."""
    lines = text.splitlines(keepends=True)
    assert old in lines[line - 1], f"line {line} no longer holds {old!r}"
    lines[line - 1] = lines[line - 1].replace(old, new, 1)
    return "".join(lines)


def tumbler(*edits: tuple[int, str, str]) -> str:
    text = TUMBLER.read_text(encoding="utf-8")
    for line, old, new in edits:
        text = edit(text, line, old, new)
    return text


def build_text(tmp_path: Path, text: str, name: str = "tumbler.py") -> tuple[Path, BuiltProject]:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    assert project.findings == [], [str(f) for f in project.findings]
    return path, ferrule.build(project)


def found(findings: list[Finding], code: str, file: Path, line: int) -> Finding:
    hits = [f for f in findings if f.code == code and f.where.line == line]
    assert hits, f"no {code} at line {line}: {[str(f) for f in findings]}"
    assert Path(hits[0].where.file).resolve() == file.resolve()
    return hits[0]


def codes(built: BuiltProject) -> list[tuple[str, int]]:
    return [(f.code, f.where.line) for f in built.findings]


# ── Tumbler ─────────────────────────────────────────────────────────────


def test_tumbler_has_one_hint_and_nothing_else(tmp_path: Path) -> None:
    # Sheet 6: R5-8 is jumpered 13 to 15 on 24vac-A, and 16 is on 24vdc.
    path, built = build_text(tmp_path, tumbler())
    assert [str(f) for f in built.findings] == [
        "tumbler.py:45: hint: The build leaves out the supplied link 15-16 on R5-8, because "
        "15 and 16 are not jumpered together. Leave that link out when you fit the jumpers. "
        "If the two pins belong together, list both in one jumpered .pin().",
    ]
    assert ferrule.new_numbers(built) == {"TS2:2": "27"}
    assert (built.project, built.numbering) == ("Tumbler", "sequential")
    assert built.file == str(path)


def test_built_project_is_plain_data(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, tumbler())
    data = built.as_dict()
    assert data["numbering"] == "sequential"
    assert {"name": "27", "origin": "derived", "anchor": "TS2:2"}.items() <= next(
        p for p in data["points"] if p["name"] == "27"
    ).items()
    assert data["findings"][0]["code"] == "link-left-out"


# ── each check ──────────────────────────────────────────────────────────

# (code, line of the finding, Tumbler edits, words of the fix)
CHECKS = [
    # Two lines into a starter whose contactor is not declared single-phase.
    ("line-count", 88, [(87, "power(L1, L2, L3)", "power(L1, L2)")], "single_phase=True"),
    (
        "line-count",
        94,
        [(94, 'wire(CB1("L10,L11,L12")) as (L10, L11, L12)', "wire(CB1) as (L10, L11)")],
        "as NAME",
    ),
    ("label-count", 88, [(88, 'OL1("L4,L5,L6")', 'OL1("L4,L5")')], "one number per line"),
    ("label-endpoint", 141, [(141, "load(SV1)", 'load(SV1("x"))')], "Move the number"),
    ("contact-twice", 127, [(127, 'R5_8.ch[4]("16")', 'R5_8.ch[1]("16")')], "as NAME"),
    ("symmetric-fed", 122, [(121, "power(ACA)", "power(P24)")], "Start the row from 24vac-A"),
    ("jumper-span", 45, [(45, '("15", "14", "13")', '("15", "13")')], "Add 14"),
    (
        "jumper-span",
        44,
        [(44, '"1..4", P0V, jumpered=True', '("1", "13"), P0V, jumpered=True')],
        "one jumper bar",
    ),
    ("linked-apart", 45, [(45, '("15", "14", "13")', '("16", "15", "14", "13")')], "Leave 16 out"),
    # A row lands 24vdc on V1, and the declaration puts V1 on 0vdc.
    (
        "pin-two-points",
        38,
        [(38, '("C1", "C2", "0V")', '("C1", "C2", "0V", "V1")')],
        "Remove V1 from the .pin(), or change the connection to 24vdc.",
    ),
    ("number-two-points", 106, [(106, 'LS2("2")', 'LS2("1")')], "its own number"),
    (
        "earth-on-supply",
        38,
        [(40, "Earth:                       PE", "Earth:                       P0V")],
        "Pin it to PE.",
    ),
    ("number-no-wire", 88, [(88, "wire(C1, ", 'wire(C1("M1,M2,M3"), ')], "Remove the number"),
    ("unused-connected", 41, [(41, '.unused("X7",', '.unused("X1", "X7",')], "Remove X1"),
    # README: the PDF omits LS4's 0V lead. Without the declaration, BU is unconnected.
    ("unconnected-pin", 65, [(65, ".pin(Return, P0V)", "")], "LS4.pin(Return, point)"),
    # README: PLC1's GRD is unconnected on the PDF.
    ("unconnected-pin", 37, [(40, "Earth:                       PE", "")], "PLC1.pin(Earth, PE)"),
    # README: the Ethernet cable is not drawn on the PDF.
    (
        "unconnected-pin",
        37,
        [(82, "eth1 = Cable(", "eth1 = None and Cable(")],
        'Cable("name", ends=(PLC1.ethernet, ...))',
    ),
    # README: wire 7 into R3 has no source on the PDF. Without its row, R3:1 is unconnected.
    ("unconnected-pin", 57, [(140, "with power(ACA):", "if False:")], 'R3.pin("1", point)'),
]


@pytest.mark.parametrize(("code", "line", "edits", "fix"), CHECKS)
def test_check_fires_with_line_and_fix(
    tmp_path: Path, code: str, line: int, edits: list[tuple[int, str, str]], fix: str
) -> None:
    path, built = build_text(tmp_path, tumbler(*edits))
    finding = found(built.findings, code, path, line)
    assert fix in finding.fix, finding.fix


def test_two_numbers_on_one_point(tmp_path: Path) -> None:
    path, built = build_text(
        tmp_path,
        """\
from ferrule import *
MAIN = Location("Main")
P24 = Rail("P24")
with MAIN:
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1").pin(Return, P24).unused("1", "2")
with Sheet("S"):
    with power(P24):
        with wire(LS1("1")): load(R1)
        with wire(LS2("2")): load(R1)
""",
        "panel.py",
    )
    finding = found(built.findings, "two-numbers", path, 11)
    assert "already numbered 1" in finding.message
    assert "write 1 at both places" in finding.fix


def test_device_unused(tmp_path: Path) -> None:
    path, built = build_text(
        tmp_path, tumbler((46, "    R4   = ", "    R9 = ControlRelay('R9'); R4 = "))
    )
    finding = found(built.findings, "device-unused", path, 46)
    assert "R9 is declared" in finding.message
    assert "R9.unused()" in finding.fix
    # The per-pin findings give way to the one for the device.
    assert not [f for f in built.findings if f.message.startswith("R9:")]


def test_fitted_location(tmp_path: Path) -> None:
    path, built = build_text(
        tmp_path,
        """from ferrule import *
MAIN, FIELD = Location("Main"), Location("Field")
L1, L2, L3, PE = Rail("L1"), Rail("L2"), Rail("L3"), Rail("PE", earth=True)
with FIELD:
    OL1 = Overload("OL1").unused("95", "96", "97", "98")
    MTR1 = Motor("MTR1").pin(Earth, PE)
with MAIN:
    C1 = Contactor("C1", fitted=[OL1]).unused("A1", "A2")
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(C1, OL1): load(MTR1)
""",
        "panel.py",
    )
    finding = found(built.findings, "fitted-location", path, 5)
    assert "OL1 is fitted to C1, which is mounted in Main" in finding.message
    assert finding.fix == "Declare OL1 in the same Location block as C1."


# ── single phase (#71) ──────────────────────────────────────────────────

SINGLE = """\
from ferrule import *
MAIN = Location("Main")
L1, N = Rail("L1"), Rail("N")
with MAIN:
    OL1 = Overload("OL1").unused("95", "96", "97", "98")
    C1 = Contactor("C1", fitted=[OL1]{option}).pin(Return, N).unused("A1")
    T1 = Transformer("T1", primary=240, secondary=24).unused("X1-1", "24v-3")
with Sheet("S"):
    with power(L1, N):
        with wire(C1, OL1("1,2")): load(T1)
"""


def test_single_phase_adds_the_jumper(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, SINGLE.format(option=", single_phase=True"), "panel.py")
    assert [f.code for f in built.errors] == []
    jumpers = [(w.number, w.start, w.end) for w in built.wires if w.kind == "jumper"]
    # Line 2 leaves the overload at 4T2 and returns through the contactor's 5L3.
    assert len(jumpers) == 1
    jumper = next(w for w in built.wires if w.kind == "jumper")
    # The jumper is listed with the row that uses the starter, and numbered in its order.
    assert (jumper.start, jumper.end, jumper.sheet, jumper.line) == ("OL1:4T2", "C1:5L3", "S", 10)
    assert jumper.number == "3"
    wires = {(w.start, w.end): w.number for w in built.wires}
    assert wires[("OL1:2T1", "T1:240v-7")] == "1"
    assert wires[("OL1:6T3", "T1:H1")] == "2"


def test_single_phase_missing_is_a_line_count_error(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, SINGLE.format(option=""), "panel.py")
    finding = found(built.findings, "line-count", path, 10)
    assert "takes 3 poles" in finding.message
    assert 'Contactor("C1", ..., single_phase=True)' in finding.fix


def test_single_phase_without_an_overload(tmp_path: Path) -> None:
    text = SINGLE.format(option=", single_phase=True").replace("fitted=[OL1], ", "")
    text = text.replace('wire(C1, OL1("1,2"))', 'wire(C1("1,2,3"), OL1)')
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "single-phase", path, 6)
    assert "remove single_phase=True" in finding.fix


def test_parallel_contacts_share_one_number(tmp_path: Path) -> None:
    text = rows(1, 2, 3).replace("wire(LS1): load(R1)", 'wire(Or(LS1, LS2("7"))): load(R1)')
    text = text.replace("wire(LS2): load(R2)", "wire(R1.contact): load(R2)")
    text = text.replace(
        'R1 = ControlRelay("R1").pin(Return, P0V).unused("1", "2")',
        'R1 = ControlRelay("R1").pin(Return, P0V)',
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []
    wires = [(w.number, w.start, w.end) for w in built.wires if w.number != "P0V"]
    assert wires[:5] == [
        ("P24", "P24", "LS1:1"),
        ("P24", "P24", "LS2:1"),
        ("7", "LS2:2", "LS1:2"),
        ("7", "LS1:2", "R1:A1"),
        ("P24", "P24", "R1:1"),
    ]


# ── the lock ────────────────────────────────────────────────────────────

ROWS = """\
from ferrule import *
MAIN = Location("Main")
P24, P0V = Rail("P24"), Rail("P0V")
with MAIN:
    R1 = ControlRelay("R1").pin(Return, P0V).unused("1", "2")
    R2 = ControlRelay("R2").pin(Return, P0V).unused("1", "2")
    R3 = ControlRelay("R3").pin(Return, P0V).unused("1", "2")
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
with Sheet("S"):
    with power(P24):
{rows}
"""
ROW = {
    1: "        with wire(LS1): load(R1)\n",
    2: "        with wire(LS2): load(R2)\n",
    3: "        with wire(LS3): load(R3)\n",
}


def rows(*which: int) -> str:
    return ROWS.format(rows="".join(ROW[n] for n in which))


def build_and_write(path: Path, text: str) -> BuiltProject:
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    ferrule.write_lock(built)
    return built


def numbers(built: BuiltProject) -> dict[str, str | None]:
    return {w.start: w.number for w in built.wires if w.start.startswith("LS")}


def test_build_writes_the_lock_and_a_second_build_changes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "tumbler.py"
    path.write_text(tumbler(), encoding="utf-8")
    assert main(["build", str(path)]) == 0
    lock = tmp_path / "ferrule.lock"
    wires = tmp_path / "tumbler.wires.csv"
    first = lock.read_bytes(), wires.read_bytes()
    assert b'"TS2:2" = "27"' in first[0]
    assert b"numbering" not in first[0]
    assert b"\r\n" not in first[0] + first[1]
    assert main(["build", str(path)]) == 0
    assert (lock.read_bytes(), wires.read_bytes()) == first


def test_build_with_an_error_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "tumbler.py"
    path.write_text(tumbler((65, ".pin(Return, P0V)", "")), encoding="utf-8")
    assert main(["build", str(path)]) == 1
    assert [p.name for p in tmp_path.iterdir()] == ["tumbler.py"]
    assert "LS4:BU (Return) is unconnected." in capsys.readouterr().out


def test_check_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "tumbler.py"
    path.write_text(tumbler(), encoding="utf-8")
    assert main(["check", str(path)]) == 0
    assert [p.name for p in tmp_path.iterdir()] == ["tumbler.py"]
    out = capsys.readouterr().out
    assert out.splitlines()[-1] == "0 errors, 0 warnings, 1 hint."


def test_check_writes_no_bytecode_for_imported_sheets(tmp_path: Path) -> None:
    (tmp_path / "sheet2.py").write_text(
        'from panel_head import *\nwith Sheet("S"):\n    with power(P24): load(R1)\n',
        encoding="utf-8",
    )
    (tmp_path / "panel_head.py").write_text(
        "from ferrule import *\n"
        'MAIN = Location("Main")\n'
        'P24, P0V = Rail("P24"), Rail("P0V")\n'
        "with MAIN:\n"
        '    R1 = ControlRelay("R1").pin(Return, P0V).unused("1", "2")\n',
        encoding="utf-8",
    )
    path = tmp_path / "panel.py"
    path.write_text("from sheet2 import *\n", encoding="utf-8")
    assert main(["check", str(path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["panel.py", "panel_head.py", "sheet2.py"]


def on_rail() -> str:
    """Return a panel whose row writes the number 5 on a point of the rail P0V.

    The last row joins R1:A1, and so LS1:2, to P0V. That shorts R1's coil and
    bypasses no switch.
    """
    text = rows(1, 2, 3).replace("wire(LS1)", 'wire(LS1("5"))')
    return text + "    with power(P0V): load(R1)\n"


def test_number_on_rail_is_a_warning(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, on_rail(), "panel.py")
    finding = found(built.findings, "number-on-rail", path, 13)
    assert finding.level == "warning"
    assert finding.fix == "Remove the number 5."
    assert numbers(built)["LS1:2"] == "P0V"


def test_check_strict_and_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "panel.py"
    path.write_text(on_rail(), encoding="utf-8")
    assert main(["check", str(path)]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "0 errors, 1 warning."
    assert main(["check", "--strict", str(path)]) == 1
    capsys.readouterr()
    assert main(["check", "--json", str(path)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [(f["code"], f["level"], f["line"]) for f in data] == [("number-on-rail", "warning", 13)]
    assert data[0]["fix"] == "Remove the number 5."


def test_check_reports_what_stops_the_recorder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(rows(1).replace('.unused("1", "2")', '.unused("9")', 1), encoding="utf-8")
    assert main(["check", str(path)]) == 1
    out = capsys.readouterr().out.splitlines()
    assert ":5: error: " in out[0]
    assert "9" in out[0]
    assert out[-1] == "1 error, 0 warnings."


def test_a_new_row_gets_the_next_number(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    first = build_and_write(path, rows(1, 2))
    assert numbers(first) == {"LS1:2": "1", "LS2:2": "2"}
    second = build_and_write(path, rows(1, 2, 3))
    assert numbers(second) == {"LS1:2": "1", "LS2:2": "2", "LS3:2": "3"}
    assert ferrule.new_numbers(second) == {"LS3:2": "3"}


def test_a_removed_row_leaves_its_number_unused(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    build_and_write(path, rows(1, 2))
    second = build_and_write(path, rows(2, 3))
    # LS1's row is gone. Its number 1 stays in the lock, and LS3 gets 3, not 1.
    assert numbers(second) == {"LS2:2": "2", "LS3:2": "3"}
    assert '"LS1:2" = "1"' in (tmp_path / "ferrule.lock").read_text(encoding="utf-8")
    third = build_and_write(path, rows(1, 2, 3))
    assert numbers(third) == {"LS1:2": "1", "LS2:2": "2", "LS3:2": "3"}


def test_a_derived_number_follows_the_highest_written_one(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    built = build_and_write(path, rows(1, 2).replace("wire(LS1)", 'wire(LS1("40"))'))
    assert numbers(built) == {"LS1:2": "40", "LS2:2": "41"}


def test_a_hand_edit_that_contradicts_the_sheets(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    build_and_write(path, rows(1, 2).replace("wire(LS1)", 'wire(LS1("40"))'))
    lock = tmp_path / "ferrule.lock"
    text = lock.read_text(encoding="utf-8")
    lock.write_text(text + '"LS1:2" = "7"\n"R1:A2" = "8"\n', encoding="utf-8")
    line = len(text.splitlines()) + 1
    built = ferrule.build(ferrule.record(path))
    # The number in the row names the point. The lock's 7 stays reserved.
    finding = found(built.findings, "lock-renumbered", path, 13)
    assert finding.level == "warning"
    assert "This row numbers the point 40, and the lock numbers it 7" in finding.message
    assert 'delete the entry "LS1:2"' in finding.fix
    finding = found(built.findings, "lock-contradicts", lock, line + 1)
    assert finding.level == "error"
    assert "on the rail P0V" in finding.message
    assert 'Delete the entry "R1:A2"' in finding.fix


def test_a_number_written_on_a_locked_point(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    build_and_write(path, rows(1, 2, 3))
    built = build_and_write(path, rows(1, 2, 3).replace("wire(LS2)", 'wire(LS2("50"))'))
    assert [(f.code, f.level) for f in built.findings] == [("lock-renumbered", "warning")]
    assert numbers(built) == {"LS1:2": "1", "LS2:2": "50", "LS3:2": "3"}
    assert ferrule.new_numbers(built) == {}
    text = rows(1, 2, 3).replace("wire(LS2)", 'wire(LS2("50"))')
    built = build_and_write(path, text.replace("wire(LS3)", "wire(LS3, R1.contact)"))
    # 2 stays reserved in the lock, and the next number follows 50.
    assert ferrule.new_numbers(built) == {"R1:2": "51"}


def test_a_hand_edit_renumbers_a_point(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    build_and_write(path, rows(1, 2))
    lock = tmp_path / "ferrule.lock"
    lock.write_text(
        lock.read_text(encoding="utf-8").replace('"LS2:2" = "2"', '"R2:A1" = "9"'), encoding="utf-8"
    )
    built = build_and_write(path, rows(1, 2, 3))
    assert built.findings == []
    assert numbers(built) == {"LS1:2": "1", "LS2:2": "9", "LS3:2": "10"}


def test_lock_entries_on_one_point_or_one_number(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    build_and_write(path, rows(1, 2))
    lock = tmp_path / "ferrule.lock"
    text = lock.read_text(encoding="utf-8")
    lock.write_text(
        text.replace('"LS2:2" = "2"', '"LS2:2" = "1"') + '"R1:A1" = "5"\n', encoding="utf-8"
    )
    built = ferrule.build(ferrule.record(path))
    lines = text.splitlines()
    ls2 = next(i for i, x in enumerate(lines, 1) if x.startswith('"LS2:2"'))
    assert "its own number" in found(built.findings, "number-two-points", lock, ls2).fix
    two = found(built.findings, "two-numbers", lock, len(lines) + 1)
    assert 'delete "R1:A1" or "LS1:2"' in two.fix


def test_a_stale_lock_entry_is_a_warning(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    build_and_write(path, rows(1))
    lock = tmp_path / "ferrule.lock"
    text = lock.read_text(encoding="utf-8")
    lock.write_text(text + '"LS9:2" = "30"\n', encoding="utf-8")
    built = build_and_write(path, rows(1, 2))
    finding = found(built.findings, "lock-stale", lock, len(text.splitlines()) + 1)
    assert finding.level == "warning"
    assert "no device LS9" in finding.message
    # The stale number stays reserved.
    assert numbers(built) == {"LS1:2": "1", "LS2:2": "31"}


def test_a_lock_that_cannot_be_read_is_left_alone(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[numbers]\n"LS1:2" = \n', encoding="utf-8")
    built = build_and_write(path, rows(1))
    finding = found(built.findings, "lock-syntax", lock, 2)
    assert "Correct the line" in finding.fix
    assert lock.read_text(encoding="utf-8").endswith('"LS1:2" = \n')


def test_a_lock_value_that_is_not_a_number(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[numbers]\n"LS1:2" = true\n', encoding="utf-8")
    built = build_and_write(path, rows(1))
    finding = found(built.findings, "lock-value", lock, 2)
    assert '"LS1:2" = "27"' in finding.fix


def declared(text: str, declaration: str) -> str:
    """Return the drawing *text* with *declaration* on line 2, under the import."""
    return text.replace("from ferrule import *\n", f"from ferrule import *\n{declaration}\n", 1)


def test_a_project_declaration_names_the_project(tmp_path: Path) -> None:
    built = build_and_write(
        tmp_path / "panel.py", declared(rows(1, 2, 3), 'Project("Line 3 Panel")')
    )
    assert (built.project, built.numbering) == ("Line 3 Panel", "sequential")
    assert built.findings == []


def test_without_a_project_declaration_the_name_is_the_file_stem(tmp_path: Path) -> None:
    built = build_and_write(tmp_path / "panel.py", rows(1))
    assert (built.project, built.numbering) == ("panel", "sequential")


def test_sheet_line_numbering_is_a_setting_not_built_yet(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    built = build_and_write(path, declared(rows(1), 'Project("Panel", numbering="sheet-line")'))
    assert built.numbering == "sheet-line"
    finding = found(built.findings, "numbering", path, 2)
    assert 'numbering="sequential"' in finding.fix
    assert numbers(built) == {"LS1:2": None}


def test_an_unknown_numbering_is_an_error_that_lists_the_formats(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    text = declared(rows(1), 'Project("Panel", numbering="by-colour")')
    project = ferrule.record(path, source=text)
    finding = found(project.findings, "project-value", path, 2)
    assert finding.level == "error"
    assert finding.fix == 'Write one of "sequential", "sheet-line".'
    assert project.numbering == "sequential"


def test_a_second_project_declaration_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    text = declared(rows(1), 'Project("Panel")\nProject("Other", numbering="sheet-line")')
    project = ferrule.record(path, source=text)
    finding = found(project.findings, "project-twice", path, 3)
    assert "The first is at panel.py:2." in finding.message
    assert (project.name, project.numbering) == ("Panel", "sequential")


def test_an_unknown_lock_key_is_a_warning_and_the_numbers_still_read(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_text(
        '# kept\nnumbering = "sheet-line"\n\n[numbers]\n"LS1:2" = "7"\n', encoding="utf-8"
    )
    built = build_and_write(path, rows(1, 2, 3))
    assert [(f.code, f.level) for f in built.findings] == [("lock-unknown", "warning")]
    finding = found(built.findings, "lock-unknown", lock, 2)
    assert "'numbering'" in finding.message
    assert 'Project("Name", numbering="sheet-line")' in finding.fix
    assert built.numbering == "sequential"
    assert numbers(built) == {"LS1:2": "7", "LS2:2": "8", "LS3:2": "9"}


@pytest.mark.parametrize("header", ["[other]", "[other.inner]", "[[other]]", '["other"]'])
def test_an_unknown_lock_table_is_reported_at_its_header(tmp_path: Path, header: str) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    text = f'[numbers]\n"LS1:2" = "7"\n\n{header}\nx = 1\n'
    lock.write_text(text, encoding="utf-8")
    built = build_and_write(path, rows(1, 2, 3))
    finding = found(built.findings, "lock-unknown", lock, 4)
    assert "'other'" in finding.message


def test_new_entries_go_at_the_end_of_the_numbers_table(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_text(
        '# kept\n# set by hand\n\n[numbers]\n"LS1:2" = "1"  # kept too\n\n[later]\n',
        encoding="utf-8",
    )
    build_and_write(path, rows(1, 2))
    assert lock.read_text(encoding="utf-8") == (
        '# kept\n# set by hand\n\n[numbers]\n"LS1:2" = "1"  # kept too\n"LS2:2" = "2"\n\n[later]\n'
    )


@pytest.mark.parametrize(
    "header", ["[numbers]  # hand edits below", "[ numbers ]", "['numbers']", '["numbers"]']
)
def test_new_entries_go_under_any_numbers_header(tmp_path: Path, header: str) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_text(f'# set by hand\n{header}\n"LS1:2" = "1"\n', encoding="utf-8")
    assert ferrule.new_numbers(build_and_write(path, rows(1, 2))) == {"LS2:2": "2"}
    assert lock.read_text(encoding="utf-8").endswith(f'{header}\n"LS1:2" = "1"\n"LS2:2" = "2"\n')
    # A second build reads the file back and has nothing to add.
    second = build_and_write(path, rows(1, 2))
    assert [f.code for f in second.findings if f.where.file == str(lock)] == []
    assert ferrule.new_numbers(second) == {}


@pytest.mark.parametrize(
    "text",
    [
        '# set by hand\nnumbers = { "LS1:2" = "1" }\n',
        '# set by hand\nnumbers."LS1:2" = "1"\n',
    ],
)
def test_a_lock_the_build_cannot_add_to_is_left_alone(tmp_path: Path, text: str) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_text(text, encoding="utf-8")
    path.write_text(rows(1, 2), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert numbers(built) == {"LS1:2": "1", "LS2:2": "2"}
    finding = found(built.findings, "lock-layout", lock, 2)
    assert "can't add 1 new number to ferrule.lock." in finding.message
    assert "[numbers] header" in finding.fix
    assert ferrule.write_lock(built) is False
    assert lock.read_text(encoding="utf-8") == text


def test_a_lock_entry_the_build_skips_is_never_written_twice(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    text = '# set by hand\n[numbers]\n"LS1:2" = true\n'
    lock.write_text(text, encoding="utf-8")
    built = build_and_write(path, rows(1, 2))
    found(built.findings, "lock-value", lock, 3)
    assert ferrule.write_lock(built) is False
    assert lock.read_text(encoding="utf-8") == text


def test_a_lock_saved_with_a_byte_order_mark(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_text('# set by hand\n[numbers]\n"LS1:2" = "7"\n', encoding="utf-8-sig")
    built = build_and_write(path, rows(1, 2, 3))
    assert built.findings == []
    assert numbers(built) == {"LS1:2": "7", "LS2:2": "8", "LS3:2": "9"}


# ── mounting (#62) ──────────────────────────────────────────────────────

MOUNT = """\
from ferrule import *
MAIN = Location("Main")
L1, L2, L3, PE = Rail("L1"), Rail("L2"), Rail("L3"), Rail("PE", earth=True)
with MAIN:
    OL1 = Overload("OL1").unused("95", "96", "97", "98")
    C1 = Contactor("C1", fitted=[OL1]).unused("A1", "A2")
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
"""


@pytest.mark.parametrize(
    "row",
    [
        "        with wire(C1, OL1): load(MTR1)\n",
        "        with wire(C1):\n            with wire(OL1): load(MTR1)\n",
        "        with wire(C1, And(OL1)): load(MTR1)\n",
        "        with wire(C1) as OUT: ...\n    with power(OUT):\n        with wire(OL1): load(MTR1)\n",
    ],
)
def test_a_mounted_point_has_no_wire_however_the_row_reaches_it(tmp_path: Path, row: str) -> None:
    _, built = build_text(tmp_path, MOUNT + row, "panel.py")
    assert built.findings == []
    assert [(w.number, w.start, w.end) for w in built.wires if "C1:" in w.start] == []
    assert [(w.number, w.start, w.end) for w in built.wires if w.start.startswith("OL1:")] == [
        ("1", "OL1:2T1", "MTR1:U"),
        ("2", "OL1:4T2", "MTR1:V"),
        ("3", "OL1:6T3", "MTR1:W"),
    ]
    assert [p.pins for p in built.points if not p.wired] == [
        ("OL1:1L1", "C1:2T1"),
        ("OL1:3L2", "C1:4T2"),
        ("OL1:5L3", "C1:6T3"),
    ]


# ── .pin() and rows ─────────────────────────────────────────────────────


def test_pin_two_points_names_the_one_pin_of_a_tuple(tmp_path: Path) -> None:
    edit = (38, '("C1", "C2", "0V")', '("C1", "C2", "0V", "V1")')
    path, built = build_text(tmp_path, tumbler(edit))
    finding = found(built.findings, "pin-two-points", path, 38)
    assert finding.message.startswith('PLC1.pin("V1", ...) puts PLC1:V1 on 0vdc,')


def test_a_pin_that_a_row_and_a_pin_put_on_two_points(tmp_path: Path) -> None:
    text = rows(1, 2, 3).replace(
        'R1 = ControlRelay("R1").pin(Return, P0V)',
        'R1 = ControlRelay("R1").pin(Return, P0V).pin("A1", P24)',
    )
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "pin-two-points", path, 5)
    assert finding.message == (
        'R1.pin("A1", ...) puts R1:A1 on P24, and R1:A1 is already connected to LS1:2.'
    )
    assert finding.fix == "Remove A1 from the .pin(), or change the connection to LS1:2."
    # The declaration adds no wire, so the fuse-bypass short is not built.
    assert ("P24", "P24", "R1:A1") not in [(w.number, w.start, w.end) for w in built.wires]


def test_two_rails_on_one_point(tmp_path: Path) -> None:
    text = rows(2, 3) + "    with power(P24): load(R1)\n    with power(P0V): load(R1)\n"
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "two-sources", path, 17)
    assert "joins P24 and P0V" in finding.message or "joins P0V and P24" in finding.message
    assert "Connect it to one of them only." in finding.fix


# PWS1's 0 V output is bonded to PE at line 5. The earth pins make PE the earth rail.
BOND = """\
from ferrule import *
MAIN = Location("Main")
L1, L2, L3, PE = Rail("L1"), Rail("L2"), Rail("L3"), Rail("PE", earth=True)
with MAIN:
    PWS1 = PowerSupply("PWS1").pin(Earth, PE).pin("-", PE)
    P24, P0V = PWS1.pos("P24"), PWS1.neg("P0V")
    HMI1 = HMI("HMI1").pin({Return: P0V, Earth: PE}).unused("ETH")
with Sheet("S"):
    with power(L1, L2, L3): load(PWS1)
    with power(P24): load(HMI1)
"""


def test_a_supply_bonded_to_earth_is_info_and_keeps_its_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, built = build_text(tmp_path, BOND, "panel.py")
    assert [(f.code, f.level, f.where.line) for f in built.findings] == [("earth-bond", "info", 5)]
    assert built.findings[0].message == "P0V is bonded to PE."
    assert (built.point("P0V").rails, built.point("PE").rails) == (("P0V",), ("PE",))
    assert "PWS1:-" in built.point("P0V").pins
    assert [(b.point, b.earth) for b in built.bonds] == [
        (built.point("P0V").id, built.point("PE").id)
    ]
    # The bond is a wire between the two points, and it carries the earth rail's name.
    wires = [(w.number, w.start, w.end, w.point) for w in built.wires]
    assert ("PE", "PE", "PWS1:-", built.point("PE").id) in wires
    assert ("P0V", "PWS1:-", "P0V", built.point("P0V").id) in wires
    # Info never fails a run, even with --strict.
    assert main(["check", "--strict", str(path)]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "0 errors, 0 warnings, 1 info."


def test_a_supply_output_whose_only_connection_is_a_bond_is_connected(tmp_path: Path) -> None:
    # Without HMI1 and the supply names, PWS1:- reaches nothing but the bond to PE.
    text = "\n".join(BOND.splitlines()[:5] + BOND.splitlines()[7:9]) + "\n"
    _, built = build_text(tmp_path, text.replace('.pin("-", PE)', '.pin("-", PE).unused("+")'))
    assert [(f.code, f.level) for f in built.findings] == [("earth-bond", "info")]


def test_a_load_pin_between_earth_and_a_rail_shorts_them(tmp_path: Path) -> None:
    # Only a source's own pin is bonded to earth. R1:A1 is a coil pin, so this is a short.
    text = BOND.replace(
        '    HMI1 = HMI("HMI1")',
        '    R1 = ControlRelay("R1").pin(Return, P0V).unused("1", "2")\n    HMI1 = HMI("HMI1")',
    )
    text += "    with power(PE): load(R1)\n    with power(P0V): load(R1)\n"
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "two-sources", path, 13)
    assert "P0V" in finding.message and "PE" in finding.message


def test_a_rail_is_earth_only_when_declared(tmp_path: Path) -> None:
    text = BOND.replace('Rail("PE", earth=True)', 'Rail("PE")')
    path, built = build_text(tmp_path, text, "panel.py")
    # PE is a plain rail, so pinning the 0 V output to it is no bond, and the
    # earth pins have no earth rail to land on.
    assert codes(built) == [("pin-two-points", 5), ("no-earth-rail", 5), ("no-earth-rail", 7)]
    finding = found(built.findings, "pin-two-points", path, 5)
    assert finding.message == (
        'PWS1.pin("-", ...) puts PWS1:- on PE, and PWS1:- is already connected to P0V.'
    )
    finding = found(built.findings, "no-earth-rail", path, 7)
    assert finding.message == "HMI1:3 is an earth pin, and the project declares no earth rail."
    assert 'PE = Rail("PE", earth=True)' in finding.fix


def test_a_pin_moved_to_earth_that_is_not_a_source_is_on_two_points(tmp_path: Path) -> None:
    # Line 10 feeds HMI1:1 from P24. Pinning it to PE puts it on two points; it is no bond.
    text = BOND.replace("{Return: P0V, Earth: PE}", '{Return: P0V, Earth: PE, "1": PE}')
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "pin-two-points", path, 7)
    assert finding.message == (
        'HMI1.pin("1", ...) puts HMI1:1 on PE, and HMI1:1 is already connected to P24.'
    )
    assert ("PE", "HMI1:1") not in [(w.start, w.end) for w in built.wires]


def test_a_label_that_takes_a_functions_only_pin_connects_it_to_neither(tmp_path: Path) -> None:
    # HMI1's only earth pin is 3. The two .pin()s disagree, so neither stands.
    text = BOND.replace(
        '.pin({Return: P0V, Earth: PE}).unused("ETH")',
        '.pin({Return: P0V, Earth: PE}) \\\n        .pin("3", P0V).unused("ETH")',
    )
    path, built = build_text(tmp_path, text, "panel.py")
    messages = sorted(
        (f.where.line, f.message) for f in built.findings if f.code == "pin-two-points"
    )
    assert messages == [
        (
            7,
            "HMI1.pin(Earth, ...) puts HMI1:3 on PE, and the .pin() at panel.py:8 puts it on "
            "P0V, so the build connects it to neither.",
        ),
        (
            8,
            'HMI1.pin("3", ...) puts HMI1:3 on P0V, and the .pin() at panel.py:7 puts it on '
            "PE, so the build connects it to neither.",
        ),
    ]
    assert "HMI1:3" not in [end for w in built.wires for end in (w.start, w.end)]
    assert "unconnected-pin" not in [f.code for f in built.findings]


def test_an_earth_pin_on_a_supply_output_is_an_error(tmp_path: Path) -> None:
    text = BOND.replace("{Return: P0V, Earth: PE}", "{Return: P0V, Earth: P0V}")
    path, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [("earth-bond", 5), ("earth-on-supply", 7)]
    finding = found(built.findings, "earth-on-supply", path, 7)
    assert finding.message == (
        "HMI1:3 is an earth pin, and this connection puts it on P0V, not on the earth rail PE."
    )
    assert finding.fix.startswith("Pin it to PE.")


def test_an_earth_pin_on_a_line_is_an_error(tmp_path: Path) -> None:
    text = BOND.replace("{Return: P0V, Earth: PE}", "{Return: P0V, Earth: L1}")
    path, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [("earth-bond", 5), ("earth-on-supply", 7)]
    finding = found(built.findings, "earth-on-supply", path, 7)
    assert "puts it on L1, not on the earth rail PE" in finding.message


EARTH_ON_0V = """\
from ferrule import *
MAIN = Location("Main")
P24, P0V, PE = Rail("P24"), Rail("P0V"), Rail("PE", earth=True)
with MAIN:
    PWS1 = PowerSupply("PWS1").unused("L1", "L2", "L3", "+").pin(Earth, PE).pin("-", P0V)
    R1 = ControlRelay("R1").pin(Return, P0V).unused("1", "2")
    HMI1 = HMI("HMI1").pin({Return: P0V, Earth: P0V}).unused("ETH")
with Sheet("S"):
    with power(P24): load(R1)
    with power(P24): load(HMI1)
"""


# The same mistakes, with every pin named by its label.
EARTH_ON_0V_LABELS = EARTH_ON_0V.replace(
    'ControlRelay("R1").pin(Return, P0V)', 'ControlRelay("R1").pin("A2", P0V)'
).replace('.pin({Return: P0V, Earth: P0V})', '.pin("2", P0V).pin("3", P0V)')


@pytest.mark.parametrize("text", [EARTH_ON_0V, EARTH_ON_0V_LABELS], ids=["functions", "labels"])
def test_an_earth_pin_on_a_0v_rail_is_an_error(tmp_path: Path, text: str) -> None:
    # Only PE is declared earth. Pinning the supply's 0 V output to the P0V rail joins
    # two sources rather than bonding them, and the earth pin on P0V is off earth.
    path, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [("two-sources", 5), ("earth-on-supply", 7)]
    assert built.bonds == []
    assert "PWS1:-" in built.point("P0V").pins
    assert found(built.findings, "earth-on-supply", path, 7).fix.startswith("Pin it to PE.")


def test_a_row_from_the_earth_rail_is_an_error(tmp_path: Path) -> None:
    text = BOND.replace(
        '    HMI1 = HMI("HMI1")',
        '    R1 = ControlRelay("R1").pin(Return, P0V).unused("1", "2")\n    HMI1 = HMI("HMI1")',
    )
    text += "    with power(PE): load(R1)\n"
    path, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [("earth-bond", 5), ("two-sources", 12)]
    finding = found(built.findings, "two-sources", path, 12)
    assert finding.message.startswith("This row starts from the earth rail PE and feeds R1:A1.")


def test_a_return_pin_on_the_earth_rail_is_an_error(tmp_path: Path) -> None:
    text = BOND.replace("{Return: P0V, Earth: PE}", "{Return: PE, Earth: PE}")
    path, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [("earth-bond", 5), ("two-sources", 7)]
    finding = found(built.findings, "two-sources", path, 7)
    assert finding.message.startswith("This connection puts HMI1:2 on the earth rail PE,")


SHIELD = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.parts import Load
L1, L2, L3, PE = Rail("L1"), Rail("L2"), Rail("L3"), Rail("PE", earth=True)


@dataclass(kw_only=True)
class Sensor(Device):
    power = Load("1", Return("2"), default=True)
    shield = Shield("SH")


with Location("Main"):
    PWS1 = PowerSupply("PWS1").pin(Earth, PE).pin("-", PE)
    P24, P0V = PWS1.pos("P24"), PWS1.neg("P0V")
    S1 = Sensor("S1").pin({Return: P0V, Shield: PE})
with Sheet("S"):
    with power(L1, L2, L3): load(PWS1)
    with power(P24): load(S1)
"""


def test_a_shield_pin_lands_on_the_earth_rail(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, SHIELD, "panel.py")
    assert [f.code for f in built.findings] == ["earth-bond"]
    assert "S1:SH" in built.point("PE").pins


def test_a_label_overrides_a_function_that_reaches_other_pins(tmp_path: Path) -> None:
    # R5-8's coil returns are 1 to 4. Pinning 4 by its label moves only that pin.
    edit = (44, '.pin("1..4", P0V, jumpered=True)', '.pin(Return, P0V).pin("4", ACB)')
    path, built = build_text(tmp_path, tumbler(edit))
    assert [f.code for f in built.errors] == []
    assert "R5-8:4" in built.point("24vac-B").pins
    assert {"R5-8:1", "R5-8:2", "R5-8:3"} <= set(built.point("0vdc").pins)


def test_two_bonds_to_earth_keep_every_name_apart(tmp_path: Path) -> None:
    # Bonding 0vdc and 24vac-B to PE is common practice. Neither joins the other.
    path, built = build_text(
        tmp_path,
        tumbler(
            (27, ".pin(Earth, PE)", '.pin(Earth, PE).pin("-", PE)'),
            (28, "secondary=24)", 'secondary=24).pin("24v-3", PE)'),
        ),
    )
    assert built.errors == [] and built.warnings == []
    bonds = [(f.where.line, f.level, f.message) for f in built.findings if f.code == "earth-bond"]
    assert bonds == [
        (27, "info", "0vdc is bonded to PE."),
        (28, "info", "24vac-B is bonded to PE."),
    ]
    wires = {(w.start, w.end): w.number for w in built.wires}
    earth = ["PWS1:PE", "PLC1:GRD", "MTR1:E", "MTR2:E", "HMI1:3", "PWS1:-", "T1:24v-3"]
    assert [wires[("PE", pin)] for pin in earth] == ["PE"] * len(earth)
    assert wires[("PWS1:-", "0vdc")] == "0vdc"
    assert wires[("T1:24v-3", "24vac-B")] == "24vac-B"
    assert "PWS1:-" in built.point("0vdc").pins
    assert "T1:24v-3" in built.point("24vac-B").pins
    assert not {"PWS1:-", "T1:24v-3"} & set(built.point("PE").pins)
