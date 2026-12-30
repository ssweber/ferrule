"""The build: findings on Tumbler, each check with file:line and a hint, and the lock.

Most cases change Tumbler's text, as tests/test_findings.py does, and build
the copy in a temporary folder, so that its lock is written there.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from refused import refused
from texts import printed, without_ratings

import ferrule
from ferrule import BuiltProject
from ferrule.cli import main
from ferrule.findings import Finding
from ferrule.grid.page import package
from ferrule.names import _code_end as code_end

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


def styled(folder: Path) -> None:
    """Write a ferrule.toml that names the `us` preset into *folder*.

    Without one, `ferrule check` prints the `style-default` info first.
    """
    (folder / "ferrule.toml").write_text('style = "us"\n', encoding="utf-8")


def build_all(tmp_path: Path, text: str) -> tuple[Path, BuiltProject]:
    """Record and build *text*, keeping the findings that recording makes."""
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return path, ferrule.build(ferrule.record(path))


def steady(built: BuiltProject) -> list[str]:
    """Return the message of each finding, sorted. A chained finding shows only its full screw.

    The rest of a chained finding follows the order of the rows:
    the screws in the chain and the row it points at.
    """
    return sorted(
        f"chained {f.problem.split(' is chained to ')[0]}" if f.code == "chained" else f.message
        for f in built.findings
    )


def found(findings: list[Finding], code: str, file: Path, line: int) -> Finding:
    hits = [f for f in findings if f.code == code and f.where.line == line]
    assert hits, f"no {code} at line {line}: {[str(f) for f in findings]}"
    assert Path(hits[0].where.file).resolve() == file.resolve()
    assert hits[0].hint, f"{code} at line {line} has no hint"
    return hits[0]


def caret_text(finding: Finding, frame: int = 0) -> str:
    """Return the text that the caret of *frame* underlines."""
    shown = finding.frames[frame]
    assert shown.caret is not None, str(finding)
    line, col, length = shown.caret
    return shown.lines[line][col : col + length]


def codes(built: BuiltProject) -> list[tuple[str, int]]:
    return [(f.code, f.where.line) for f in built.findings]


# ── Tumbler ─────────────────────────────────────────────────────────────


def test_tumbler_has_one_info_and_the_notes_on_its_ratings(tmp_path: Path) -> None:
    # Sheet 6: R5-8 is jumpered 13 to 15 on 24vac-A, and 16 is on 24vdc.
    path, built = build_text(tmp_path, tumbler())
    unchecked = ("overload-unchecked", "contactor-unchecked")
    rest = [f for f in without_ratings(built.findings) if f.code not in unchecked]
    assert [f.render(lambda _: "tumbler.py") for f in rest] == [
        "[link-left-out] info\n"
        " --> tumbler.py:119:18\n"
        "  |\n"
        '  |  .pin(("15", "14", "13"), TB3[2], jumpered=True))   # ch 1-3 contact commons, fed at 15. Each terminal of TB3.A has one wire in the box, and which wire is on 2 is not known.\n'
        "  |       ^^^^^^^^^^^^^^^^^^ 15 and 16 are not jumpered together\n"
        "  |\n"
        "  = hint: leave the supplied link 15-16 out when you fit the jumpers",
    ]
    assert [f.concise(lambda _: "tumbler.py") for f in rest] == [
        "tumbler.py:119:18: info[link-left-out]: 15 and 16 are not jumpered together"
    ]
    # The part classes state the ratings of CB1, C1, C2, OL1 and OL2. The PDF gives no size for the
    # motors, so the build can't compare the last four with anything.
    assert "rating-missing" not in [f.code for f in built.findings]
    assert [(f.level, f.problem) for f in built.findings if f.code in unchecked] == [
        ("info", f"{motor} states no {what}, so the build did not check the {rating} of {part}")
        for motor, what, rating, part in (
            ("MTR1", "nameplate current", "range", "OL1"),
            ("MTR2", "nameplate current", "range", "OL2"),
            ("MTR1", "hp=", "rating", "C1"),
            ("MTR2", "hp=", "rating", "C2"),
        )
    ]
    assert ferrule.new_numbers(built) == {"27": ("TS2:2", "R3:A1")}
    assert built.project == "Tumbler"
    assert built.file == str(path)


def test_built_project_is_plain_data(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, tumbler())
    data = built.as_dict()
    assert data["project"] == "Tumbler"
    (point,) = [p for p in data["points"] if p["name"] == "27"]
    assert (point["origin"], point["locked"]) == ("derived", ("TS2:2", "R3:A1"))
    assert "link-left-out" in [f["code"] for f in data["findings"]]


# ── each check ──────────────────────────────────────────────────────────

# (code, line of the finding, Tumbler edits, words of the hint)
CHECKS = [
    # Two lines into a starter whose contactor is not declared single-phase.
    (
        "line-count",
        156,
        [(155, "power(TB1.L1, TB1.L2, TB1.L3)", "power(TB1.L1, TB1.L2)")],
        "single_phase=True",
    ),
    (
        "line-count",
        160,
        [
            (160, 'wire(CB1("L10,L11,L12")) as (L10, L11, L12)', "wire(CB1) as (L10, L11)"),
            (162, "power(L10, L12)", "power(L10, L11)"),
        ],
        "as NAME",
    ),
    ("label-count", 156, [(156, 'OL1("L4,L5,L6")', 'OL1("L4,L5")')], "one number per line"),
    ("label-endpoint", 217, [(217, "load(SV1)", 'load(SV1("x"))')], "move the number"),
    ("contact-twice", 197, [(197, 'R8("16")', 'R5("16")')], "as NAME"),
    # FU1 is in a wire() header, and feed(FU1) would be its second row.
    ("contact-twice", 173, [(173, "sense(PLC1.x[1])", "feed(FU1)")], "power(FU1)"),
    ("not-fed", 171, [(171, "power(TB2.P)", "power(FU1)")], "as NAME"),
    ("not-fed", 217, [(217, 'power(R3.valve("8")', "power(LS1")], "as NAME"),
    # README: the PDF draws OL1's trip contact on 98-99, which is the NO pair.
    (
        "guard-not-in-series",
        192,
        [(192, 'OL1.trip.nc("17")', 'OL1.trip.no("17")')],
        "put OL1.trip.nc in series with C1.coil",
    ),
    (
        "symmetric-fed",
        192,
        [(191, "power(TB3.A,", "power(TB2.P,")],
        "start the row from TB3[2]",
    ),
    ("jumper-span", 119, [(119, '("15", "14", "13")', '("15", "13")')], "add 14"),
    (
        "jumper-span",
        118,
        [(118, '"1..4", TB2.N, jumpered=True', '("1", "13"), TB2.N, jumpered=True')],
        "pins that one jumper links",
    ),
    (
        "linked-apart",
        119,
        [(119, '("15", "14", "13")', '("16", "15", "14", "13")')],
        "leave 16 out",
    ),
    # A row lands 24vdc on V1, and the declaration puts V1 on 0vdc.
    (
        "pin-two-points",
        109,
        [(109, '("C1", "C2", "C0")', '("C1", "C2", "C0", "V1")')],
        "remove V1 from the .pin(), or change the connection to DC_24V",
    ),
    ("number-two-points", 174, [(174, 'LS2("2")', 'LS2("1")')], "its own number"),
    # The caret is on DC_0V, on line 44 of the .pin() that starts on line 42.
    (
        "earth-on-supply",
        113,
        [(113, "Earth:               PE", "Earth:               DC_0V")],
        "pin it to PE",
    ),
    ("number-no-wire", 156, [(156, "wire(C1, ", 'wire(C1("M1,M2,M3"), ')], "remove the number"),
    # README: the PDF puts PLC1's C0 on 24vdc, the supply of V1 and V2.
    (
        "reference-supply",
        110,
        [
            (109, '("C1", "C2", "C0")', '("C1", "C2")'),
            (110, '("V1", "V2")', '("V1", "V2", "C0")'),
        ],
        "connect PLC1:C0 to the other side of PWS1, the supply that PLC1:V1 and PLC1:V2 are on",
    ),
    ("spare-connected", 114, [(114, '.spare("X7",', '.spare("X1", "X7",')], "remove X1"),
    # README: the PDF omits LS4's 0V lead. Without the declaration, BU is unconnected.
    ("unconnected-pin", 135, [(135, ".pin(Return, TB2.N)", "")], "LS4.pin(Return, point)"),
    # README: PLC1's GRD is unconnected on the PDF.
    ("unconnected-pin", 108, [(113, "Earth:               PE", "")], "PLC1.pin(Earth, PE)"),
    # README: the Ethernet cable is not drawn on the PDF.
    (
        "unconnected-pin",
        108,
        [(149, "eth1 = Cable(", "eth1 = None and Cable(")],
        'Cable("name", ends=(PLC1.ethernet, ...))',
    ),
    # Without the gas valve's row, R3's valve output is unconnected.
    (
        "unconnected-pin",
        127,
        [(217, 'with power(R3.valve("8"), ret=R3["A2"]):', "if False:")],
        'R3.pin("2", point)',
    ),
    # Without its row on sheet 4, R4's contact is in no row. Its coil is still in one.
    (
        "contacts-unused",
        121,
        [(175, 'with wire(R4.contact.no("3")):', "if False:")],
        'R4.spare("contact")',
    ),
]


@pytest.mark.parametrize(("code", "line", "edits", "hint"), CHECKS)
def test_check_fires_with_line_and_hint(
    tmp_path: Path, code: str, line: int, edits: list[tuple[int, str, str]], hint: str
) -> None:
    path, built = build_text(tmp_path, tumbler(*edits))
    finding = found(built.findings, code, path, line)
    assert hint in finding.hint, finding.hint


def test_an_or_that_lists_one_point_twice_builds_with_a_warning(tmp_path: Path) -> None:
    # Sam ruled on 2026-12-09 that a drawing may show one point as two branches, and that the
    # build warns in case it is a slip. The check reads an Or inside another Or too.
    path, built = build_text(
        tmp_path,
        """\
from ferrule import *
from ferrule.hardware.generic import *
P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(Or(X1, X1)): load(R2)
    with power(P, ret=N1):
        with wire(Or(LS2.no, Or(X1, X1))): load(R3)
""",
        "panel.py",
    )
    assert not built.errors, [str(f) for f in built.errors]
    twice = [(f.level, f.where.line) for f in built.findings if f.code == "branch-twice"]
    assert twice == [("warning", 14), ("warning", 16)]
    finding = found(built.findings, "branch-twice", path, 14)
    assert finding.message == "X1 is two branches of this Or"
    assert caret_text(finding) == "Or(X1, X1)"
    assert "write it in place of one X1" in finding.hint
    # A branch that starts from a named point brings in that point, so it is not always closed.
    assert "or-always-closed" not in [f.code for f in built.findings]


OR_ALWAYS_CLOSED = """from ferrule import *
from ferrule.hardware.generic import *
P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    MTR1 = Motor("MTR1").pin(Earth, PE)
    TB = Strip("TB", T=Terminals(12, wires=4))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(Or(TB[1, 2, 3], TB[4, 5, 6])): load(MTR1)
    with power(P, ret=N1):
        with wire(Or(And(TB[7], Or(TB[8], TB[9])), TB[10])): load(R1)
    with power(P, ret=N1):
        with wire({header}): load(R2)
"""


def test_an_or_that_never_opens_builds_with_a_warning(tmp_path: Path) -> None:
    # Sam ruled on 2026-12-10, after pyrung's RUNG_TAUTOLOGY, that an Or whose every branch is
    # only terminals or cores builds and draws as written, with a warning.
    path, built = build_text(tmp_path, OR_ALWAYS_CLOSED.format(header="LS1.no"), "panel.py")
    assert not built.errors, [str(f) for f in built.errors]
    closed = [(f.level, f.where.line) for f in built.findings if f.code == "or-always-closed"]
    # The Or inside the second one is part of its warning.
    assert closed == [("warning", 14), ("warning", 16)]
    finding = found(built.findings, "or-always-closed", path, 14)
    assert finding.message == (
        "(TB[1], TB[2], TB[3]) and (TB[4], TB[5], TB[6]) are always closed, so this Or never opens"
    )
    assert caret_text(finding) == "Or(TB[1, 2, 3], TB[4, 5, 6])"
    assert "Put a contact in each branch" in finding.hint
    nested = found(built.findings, "or-always-closed", path, 16)
    assert nested.message.startswith("And(TB[7], Or(TB[8], TB[9])) and TB[10] are always closed")


def test_a_branch_of_terminals_beside_a_part_is_bypassed_and_gets_no_warning(
    tmp_path: Path,
) -> None:
    # The branch is the error `bypassed`, which the warning does not repeat.
    path, built = build_text(
        tmp_path, OR_ALWAYS_CLOSED.format(header="Or(LS1.no, TB[11])"), "panel.py"
    )
    assert found(built.findings, "bypassed", path, 18).level == "error"
    assert [f.where.line for f in built.findings if f.code == "or-always-closed"] == [14, 16]


def test_two_numbers_on_one_point(tmp_path: Path) -> None:
    path, built = build_text(
        tmp_path,
        """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
(DC_24V,) = Rail.supply("DC_24V")
with MAIN:
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1").pin(Return, DC_24V).spare("13", "14")
with Sheet("S"):
    with power(DC_24V):
        with wire(LS1.no("1")): load(R1)
        with wire(LS2.no("2")): load(R1)
""",
        "panel.py",
    )
    finding = found(built.findings, "two-numbers", path, 12)
    assert finding.message == "One point is numbered 2 and 1."
    assert [f.where.line for f in finding.frames] == [12, 11]
    assert "write 1 at both places" in finding.hint


def test_device_unused(tmp_path: Path) -> None:
    path, built = build_text(
        tmp_path, tumbler((121, "    R4   = ", "    R9 = ControlRelay('R9'); R4 = "))
    )
    finding = found(built.findings, "device-unused", path, 121)
    assert finding.message == "no row, .pin() or cable uses it"
    assert caret_text(finding) == "ControlRelay('R9')"
    assert "R9.spare()" in finding.hint
    # The per-pin findings give way to the one for the device.
    assert not [f for f in built.findings if f.message.startswith("R9:")]


def test_fitted_location(tmp_path: Path) -> None:
    path, built = build_text(
        tmp_path,
        """from ferrule import *
from ferrule.hardware.generic import *
MAIN, FIELD = Location("Main"), Location("Field")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac"); PE = Rail.earth("PE")
with FIELD:
    OL1 = Overload("OL1").spare("95", "96", "97", "98")
    MTR1 = Motor("MTR1").pin(Earth, PE)
with MAIN:
    C1 = Contactor("C1").mount(OL1).spare("A1", "A2")
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(C1, OL1): load(MTR1)
""",
        "panel.py",
    )
    # The caret is on the .mount() call, not on OL1's declaration.
    finding = found(built.findings, "mount-location", path, 9)
    assert caret_text(finding) == "OL1"
    assert finding.message == "mounted on C1, which is in Main"
    assert finding.hint == "declare OL1 in the same Location block as C1"


# ── single phase ──────────────────────────────────────────────────

SINGLE = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
L1, N = Rail.supply("L1", neutral="N", volts="240vac")
with MAIN:
    OL1 = Overload("OL1").spare("95", "96", "97", "98")
    C1 = Contactor("C1"{option}).mount(OL1).pin(Return, N).spare("A1")
    T1 = Transformer("T1", primary="240vac", secondary="24vac").spare("X1", "X2")
with Sheet("S"):
    with power(L1, N):
        with wire(C1, OL1("1,2")): load(T1)
"""


def test_single_phase_adds_the_jumper(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, SINGLE.format(option=", single_phase=True"), "panel.py")
    assert [f.code for f in built.errors] == []
    jumpers = printed([(w.number, w.start, w.end) for w in built.wires if w.kind == "jumper"])
    # Line 2 leaves the overload at 4T2 and returns through the contactor's 5L3.
    assert len(jumpers) == 1
    jumper = next(w for w in built.wires if w.kind == "jumper")
    # The jumper is listed with the row that uses the starter, and numbered in its order.
    assert printed((jumper.start, jumper.end, jumper.sheet, jumper.line)) == (
        "OL1:4T2",
        "C1:5L3",
        2,
        11,
    )
    assert jumper.number == "3"
    wires = printed({(w.start, w.end): w.number for w in built.wires})
    assert wires[("OL1:2T1", "T1:H1")] == "1"
    assert wires[("OL1:6T3", "T1:H2")] == "2"


def test_single_phase_missing_is_a_line_count_error(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, SINGLE.format(option=""), "panel.py")
    finding = found(built.findings, "line-count", path, 11)
    assert "takes 3 poles" in finding.message
    assert finding.hint == (
        'start the row from 3 lines, or, for a single-phase load, declare Contactor("C1", ..., '
        "single_phase=True)"
    )


def test_single_phase_without_an_overload(tmp_path: Path) -> None:
    text = SINGLE.format(option=", single_phase=True").replace(".mount(OL1)", "")
    text = text.replace('wire(C1, OL1("1,2"))', 'wire(C1("1,2,3"), OL1)')
    path, built = build_text(tmp_path, text, "panel.py")
    # Contactor.check(view) reports it, from the check registry.
    finding = found(built.findings, "single-phase", path, 7)
    assert finding.message == "no three-pole overload is mounted to take the jumper"
    assert caret_text(finding) == "single_phase=True"
    assert finding.hint == "mount a three-pole overload on it, or remove single_phase=True"


def test_single_phase_with_three_lines_names_the_option(tmp_path: Path) -> None:
    text = SINGLE.format(option=", single_phase=True")
    text = text.replace(
        'L1, N = Rail.supply("L1", neutral="N", volts="240vac")',
        'L1, L2, N = Rail.supply("L1", "L2", neutral="N", volts="120/240vac")',
    )
    text = text.replace("power(L1, N)", "power(L1, L2, N)").replace('OL1("1,2")', 'OL1("1,2,3")')
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "line-count", path, 11)
    assert finding.message == "takes 2 lines with single_phase=True, and the row brings 3"
    assert finding.hint == "start the row from 2 lines, or remove single_phase=True"


def test_parallel_contacts_share_one_number(tmp_path: Path) -> None:
    text = rows(1, 2, 3).replace(
        "wire(LS1.no): load(R1)", 'wire(Or(LS1.no, LS2.no("7"))): load(R1)'
    )
    text = text.replace("wire(LS2.no): load(R2)", "wire(R1.contact): load(R2)")
    text = text.replace(
        'R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")',
        'R1 = ControlRelay("R1").pin(Return, DC_0V)',
    )
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []
    wires = printed([(w.number, w.start, w.end) for w in built.wires if w.number != "DC_0V"])
    assert wires[:5] == [
        ("DC_24V", "DC_24V", "LS1:13"),
        ("DC_24V", "DC_24V", "LS2:13"),
        ("7", "LS2:14", "LS1:14"),
        ("7", "LS1:14", "R1:A1"),
        ("DC_24V", "DC_24V", "R1:13"),
    ]


# ── the lock ────────────────────────────────────────────────────────────

ROWS = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
with MAIN:
    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")
    R2 = ControlRelay("R2").pin(Return, DC_0V).spare("13", "14")
    R3 = ControlRelay("R3").pin(Return, DC_0V).spare("13", "14")
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
with Sheet("S"):
    with power(DC_24V):
{rows}
"""
ROW = {
    1: "        with wire(LS1.no): load(R1)\n",
    2: "        with wire(LS2.no): load(R2)\n",
    3: "        with wire(LS3.no): load(R3)\n",
}


def rows(*which: int) -> str:
    return ROWS.format(rows="".join(ROW[n] for n in which))


def build_and_write(path: Path, text: str) -> BuiltProject:
    """Build *text*, a drawing of `rows()`, and write its lock. The devices in no row are spare."""
    for n in ROW:
        # An unused device is an error, and `write_lock()` writes nothing after one.
        if f"load(R{n})" not in text:
            pins = '.pin(Return, DC_0V).spare("13", "14")'
            text = text.replace(f'ControlRelay("R{n}"){pins}', f'ControlRelay("R{n}").spare()')
            text = text.replace(f'LimitSwitch("LS{n}")', f'LimitSwitch("LS{n}").spare()')
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    ferrule.write_lock(built)
    return built


# The lists that `ferrule build` writes, by the name in each file's name, in the order it writes them.
LISTS = ("wires", "terminals", "field", "io", "bom")


def numbers(built: BuiltProject) -> dict[str, str | None]:
    return {str(w.start): w.number for w in built.wires if str(w.start).startswith("LS")}


def test_lock_writes_the_lock_and_a_build_after_it_changes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "tumbler.py"
    path.write_text(tumbler(), encoding="utf-8")
    assert main(["lock", str(path)]) == 0
    lock = tmp_path / "ferrule.lock"
    files = [lock, *(tmp_path / f"tumbler.{name}.csv" for name in LISTS)]
    first = [file.read_bytes() for file in files]
    assert b'"27" = ["TS2:2", "R3:A1"]' in first[0]
    assert all(b"\r\n" not in text for text in first)
    # A clean list starts with its header and holds no note.
    assert first[1].startswith(
        b"Wire,From,To,Color,Gauge,Kind,Sheet,Source\nL1,L1,TB1:2,BLK,,,2,tumbler.py:153\n"
    )
    assert first[2].startswith(b"Strip,Location,Terminal,Wire,Far end,Jumper\n")
    assert first[3].startswith(b"Location,End,Wire,Cable,Far end,Far location,Device,Description\n")
    assert first[4].startswith(b"Module,Channel,Address,Name,Terminal,Wire,Device,Description\n")
    # The BOM lists the maker and the short description that the part class states.
    assert first[5].startswith(
        b"Part,Type,Maker,Description,Quantity,Tags\n"
        b"C0-04THM,PlcModule,AutomationDirect,4-Channel Thermocouple Input Module,1,AI2\n"
    )
    assert all(b"NOT CLEAN" not in text for text in first)
    pages = {p.name: p.read_bytes() for p in tmp_path.glob("*.svg")}
    assert main(["build", str(path)]) == 0
    assert [file.read_bytes() for file in files] == first
    assert {p.name: p.read_bytes() for p in tmp_path.glob("*.svg")} == pages


def test_build_writes_each_page_and_removes_a_page_that_is_gone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(rows(1, 2, 3), encoding="utf-8")
    # The build removes only the page files of this drawing, so it keeps these.
    others = ["panel.page-notes.svg", "panel2.page-9.svg", "panel.page-9.svg.bak"]
    for name in ["panel.page-9.svg", "panel.page-9.1.svg", *others]:
        (tmp_path / name).write_text("old", encoding="utf-8")
    assert main(["check", str(path)]) == 0
    assert (tmp_path / "panel.page-9.svg").exists()
    assert main(["build", str(path)]) == 0
    built = ferrule.build(ferrule.record(path))
    pages = [f"panel.page-{page.label}.svg" for page in package(built).pages]
    assert pages
    assert sorted(p.name for p in tmp_path.glob("*.svg*")) == sorted([*pages, *others])
    out = capsys.readouterr().out
    assert "panel.page-9.1.svg. This drawing has no such page.\n" in out
    for name in pages:
        text = (tmp_path / name).read_text(encoding="utf-8")
        assert "<svg" in text and "NOT CLEAN" not in text


def test_build_goes_on_when_it_cannot_remove_an_old_page(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def locked(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError(13, "Permission denied")

    path = tmp_path / "panel.py"
    path.write_text(rows(1, 2, 3), encoding="utf-8")
    (tmp_path / "panel.page-9.svg").write_text("old", encoding="utf-8")
    (tmp_path / "panel.page-8.svg").mkdir()
    monkeypatch.setattr(Path, "unlink", locked)
    assert main(["build", str(path)]) == 1
    out = capsys.readouterr().out
    assert (
        f"Could not remove {tmp_path / 'panel.page-9.svg'}. This drawing has no such page. "
        "If a program such as Excel or Acrobat has it open, close it and build again.\n"
    ) in out
    assert "page-8" not in out
    assert (tmp_path / "panel.wires.csv").exists()


def _locks(monkeypatch: pytest.MonkeyPatch, method: str, *names: str) -> None:
    """Make *method* of `Path` raise PermissionError for the files *names*, as Excel does."""
    real = getattr(Path, method)

    def locked(self: Path, *args: object, **kwargs: object) -> object:
        if self.name in names:
            raise PermissionError(13, "Permission denied")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, method, locked)


def test_build_writes_the_other_files_when_a_program_holds_one_open(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(rows(1, 2, 3), encoding="utf-8")
    page = f"panel.page-{package(ferrule.build(ferrule.record(path))).pages[0].label}.svg"
    held = ["panel.wires.csv", page, "panel.package.pdf"]
    _locks(monkeypatch, "write_bytes", *held)
    assert main(["build", str(path)]) == 1
    out = capsys.readouterr().out
    for name in held:
        assert not (tmp_path / name).exists()
        assert (
            f"Could not write {tmp_path / name}. "
            "If a program such as Excel or Acrobat has it open, close it and build again.\n"
        ) in out
    assert out.count("Could not write") == 3
    for name in ["panel.terminals.csv", "panel.field.csv", "panel.io.csv", "panel.bom.csv"]:
        assert (tmp_path / name).exists()
    assert "Wrote" in out


def test_build_goes_on_when_a_program_holds_a_file_open_for_reading(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(rows(1, 2, 3), encoding="utf-8")
    assert main(["build", str(path)]) == 0
    capsys.readouterr()
    _locks(monkeypatch, "read_bytes", "panel.io.csv")
    assert main(["build", "--json", str(path)]) == 1
    captured = capsys.readouterr()
    # The JSON on stdout stays whole, because the line goes to stderr.
    assert all(finding["level"] == "info" for finding in json.loads(captured.out))
    assert f"Could not write {tmp_path / 'panel.io.csv'}. " in captured.err


def test_an_error_of_the_pages_marks_the_pages_and_not_the_lists(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    tags = [f"LS{n}" for n in range(1, 31)]
    switches = "".join(f'    {tag} = LimitSwitch("{tag}")\n' for tag in tags)
    path.write_text(
        "from ferrule import *\nfrom ferrule.hardware.generic import *\n"
        'P, N = Rail.supply("P", neutral="N", volts="24vdc")\nwith Location("Main"):\n'
        f'    R1 = ControlRelay("R1").spare("contact")\n{switches}'
        'with Sheet("S"):\n    with power(P, ret=N):\n'
        f"        with wire(Or({', '.join(f'{tag}.no' for tag in tags)})): load(R1)\n",
        encoding="utf-8",
    )
    built = ferrule.build(ferrule.record(path))
    found = package(built)
    assert not built.errors
    assert [f.code for f in found.findings if f.level == "error"] == ["row-not-drawn"]
    assert main(["build", str(path)]) == 1
    assert found.pages
    for page in found.pages:
        text = (tmp_path / f"panel.page-{page.label}.svg").read_text(encoding="utf-8")
        assert "NOT CLEAN: the build found 1 error." in text
    assert "NOT CLEAN" not in (tmp_path / "panel.wires.csv").read_text(encoding="utf-8")


def test_build_with_an_error_writes_the_lists_marked_not_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "tumbler.py"
    path.write_text(tumbler((135, ".pin(Return, TB2.N)", "")), encoding="utf-8")
    assert main(["build", str(path)]) == 1
    pages = [p.name for p in tmp_path.glob("tumbler.page-*.svg")]
    assert pages
    # The lock is not created.
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        ["tumbler.py", *(f"tumbler.{name}.csv" for name in LISTS), *pages, "tumbler.package.pdf"]
    )
    for name in pages:
        assert "NOT CLEAN: the build found 1 error." in (tmp_path / name).read_text("utf-8")
    out = capsys.readouterr().out
    assert "[unconnected-pin] error\n" in out
    assert "LS4:BU (Return) is unconnected\n" in out
    assert "tumbler.package.pdf, marked not clean.\n" in out
    assert "ferrule.lock" not in out
    for name in LISTS:
        assert f"tumbler.{name}.csv, marked not clean.\n" in out
        lines = (tmp_path / f"tumbler.{name}.csv").read_text(encoding="utf-8").splitlines()
        assert lines[0] == "NOT CLEAN: the build found 1 error. This output may be wrong."
    lines = (tmp_path / "tumbler.wires.csv").read_text(encoding="utf-8").splitlines()
    assert lines[1:3] == [
        "Wire,From,To,Color,Gauge,Kind,Sheet,Source",
        "L1,L1,TB1:2,BLK,,,2,tumbler.py:153",
    ]
    assert main(["check", str(path)]) == 1


def test_build_with_an_error_and_out_writes_the_marked_list_there(tmp_path: Path) -> None:
    path = tmp_path / "tumbler.py"
    out = tmp_path / "out"
    path.write_text(tumbler((135, ".pin(Return, TB2.N)", "")), encoding="utf-8")
    assert main(["build", "--out", str(out), str(path)]) == 1
    assert not (tmp_path / "ferrule.lock").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out", "tumbler.py"]
    text = (out / "tumbler.wires.csv").read_text(encoding="utf-8")
    assert text.startswith(
        "NOT CLEAN: the build found 1 error. This output may be wrong.\nWire,From,To,Color,Gauge,Kind,Sheet,Source\n"
    )


def test_lock_with_errors_leaves_the_lock_alone_and_counts_the_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    path.write_text(rows(1, 2, 3), encoding="utf-8")
    assert main(["lock", str(path)]) == 0
    before = lock.read_bytes()
    # R1 and R4 have no return, and the row of LS4 needs a new number.
    text = rows(1, 2, 3).replace(".pin(Return, DC_0V)", "", 1)
    text = text.replace(
        "    LS3 =",
        '    R4 = ControlRelay("R4").spare("13", "14")\n    LS4 = LimitSwitch("LS4")\n    LS3 =',
    )
    text += "        with wire(LS4.no): load(R4)\n"
    path.write_text(text, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert ferrule.new_numbers(built) == {"4": ("LS4:14", "R4:A1")}
    assert [f.code for f in built.errors] == ["unconnected-pin", "unconnected-pin"]
    capsys.readouterr()
    assert main(["lock", "--json", str(path)]) == 1
    assert lock.read_bytes() == before
    # `uv run pytest` sets a variable that puts "uv run" before the command.
    said = capsys.readouterr().err.replace("`uv run ", "`")
    assert "ferrule.lock. Fix the errors, and run `ferrule lock " in said
    lines = (tmp_path / "panel.wires.csv").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "NOT CLEAN: the build found 2 errors. This output may be wrong."
    assert ("4", "LS4:14", "R4:A1") in {tuple(line.split(",")[:3]) for line in lines}
    # Fixing the errors writes a clean list over the marked one and adds the number.
    path.write_text(
        text.replace('("R4")', '("R4").pin(Return, DC_0V)').replace(
            'ControlRelay("R1")', 'ControlRelay("R1").pin(Return, DC_0V)'
        ),
        encoding="utf-8",
    )
    assert main(["lock", str(path)]) == 0
    assert b'"4" = ["LS4:14", "R4:A1"]' in lock.read_bytes()
    clean = (tmp_path / "panel.wires.csv").read_text(encoding="utf-8")
    assert clean.startswith("Wire,From,To,Color,Gauge,Kind,Sheet,Source\n")


def test_lock_with_only_warnings_writes_as_a_clean_build(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(rows(1, 2, 3) + "    with power(DC_24V): ...\n", encoding="utf-8")
    styled(tmp_path)
    assert main(["lock", "--concise", str(path)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].endswith(":18:10: warning[empty-power]: feeds nothing")
    assert out[1] == "0 errors, 1 warning."
    assert main(["lock", "--strict", str(path)]) == 1
    assert (tmp_path / "ferrule.lock").exists()
    text = (tmp_path / "panel.wires.csv").read_text(encoding="utf-8")
    assert text.startswith("Wire,From,To,Color,Gauge,Kind,Sheet,Source\n")


def test_check_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "tumbler.py"
    path.write_text(tumbler(), encoding="utf-8")
    styled(tmp_path)
    assert main(["check", str(path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["ferrule.toml", "tumbler.py"]
    out = capsys.readouterr().out
    assert out.splitlines()[-1] == "0 errors, 0 warnings, 6 info."


def test_check_and_build_print_the_findings_of_the_pages(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from test_page import EARTH

    path = tmp_path / "panel.py"
    path.write_text(EARTH, encoding="utf-8")
    for command in ("check", "build"):
        assert main([command, "--concise", str(path)]) == 0
        out = capsys.readouterr().out
        # The page draws no symbol with an earth pin for HTR1, which the build alone does not know.
        assert "warning[earth-not-drawn]" in out, command
        assert main([command, "--strict", "--concise", str(path)]) == 1
        capsys.readouterr()


def test_check_writes_no_bytecode_for_imported_sheets(tmp_path: Path) -> None:
    (tmp_path / "sheet2.py").write_text(
        'from panel_head import *\nwith Sheet("S"):\n    with power(DC_24V): load(R1)\n',
        encoding="utf-8",
    )
    (tmp_path / "panel_head.py").write_text(
        "from ferrule import *\n"
        "from ferrule.hardware.generic import ControlRelay\n"
        'MAIN = Location("Main")\n'
        'DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")\n'
        "with MAIN:\n"
        '    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")\n',
        encoding="utf-8",
    )
    path = tmp_path / "panel.py"
    path.write_text("from sheet2 import *\n", encoding="utf-8")
    assert main(["check", str(path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["panel.py", "panel_head.py", "sheet2.py"]


def on_rail() -> str:
    """Return a panel whose row writes the number 5 on a point of the rail DC_0V.

    The last row joins R1:A1, and so LS1:14, to DC_0V. R1 returns to DC_24V, so
    its coil is between two supplies. The row bypasses no switch. LS1 shorts
    the supply when it closes, which is a second warning.
    """
    text = rows(1, 2, 3).replace("wire(LS1.no)", 'wire(LS1.no("5"))')
    text = text.replace("pin(Return, DC_0V)", "pin(Return, DC_24V)", 1)
    return text + "    with power(DC_0V): load(R1)\n"


def test_number_on_rail_is_a_warning(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, on_rail(), "panel.py")
    finding = found(built.findings, "number-on-rail", path, 14)
    assert finding.level == "warning"
    assert finding.message == "5 on a point of the rail DC_0V"
    assert finding.hint == "remove the number 5; every wire on the point carries DC_0V"
    assert numbers(built)["LS1:14"] == "DC_0V"


def test_check_strict_and_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "panel.py"
    path.write_text(on_rail(), encoding="utf-8")
    styled(tmp_path)
    assert main(["check", str(path)]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "0 errors, 2 warnings."
    assert main(["check", "--strict", str(path)]) == 1
    capsys.readouterr()
    assert main(["check", "--json", str(path)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [(f["code"], f["level"]) for f in data] == [
        ("number-on-rail", "warning"),
        ("short-when-closed", "warning"),
    ]
    assert data[0]["hint"] == "remove the number 5; every wire on the point carries DC_0V"
    assert data[0]["problem"] == ""
    [frame] = data[0]["frames"]
    assert (frame["line"], frame["col"], frame["label"]) == (
        14,
        26,
        "5 on a point of the rail DC_0V",
    )
    assert frame["file"] == str(path)
    assert frame["lines"] == ['with wire(LS1.no("5")): load(R1)']
    assert frame["caret"] == [0, 17, 3]
    assert main(["check", "--concise", str(path)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].endswith(":14:26: warning[number-on-rail]: 5 on a point of the rail DC_0V")
    assert out[-1] == "0 errors, 2 warnings."


def test_check_reports_a_name_that_the_recorder_cant_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(rows(1, 2, 3).replace('.spare("13", "14")', '.spare("9")', 1), encoding="utf-8")
    styled(tmp_path)
    assert main(["check", str(path)]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "[unknown-pin] error"
    assert out[1].endswith(":6:54")
    assert "9" in out[4]
    assert out[-1] == "1 error, 0 warnings."
    assert main(["check", "--json", str(path)]) == 1
    [data] = json.loads(capsys.readouterr().out)
    assert (data["code"], data["frames"][0]["line"]) == ("unknown-pin", 6)
    assert data["hint"]


def test_a_new_row_gets_the_next_number(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    first = build_and_write(path, rows(1, 2))
    assert numbers(first) == {"LS1:14": "1", "LS2:14": "2"}
    second = build_and_write(path, rows(1, 2, 3))
    assert numbers(second) == {"LS1:14": "1", "LS2:14": "2", "LS3:14": "3"}
    assert ferrule.new_numbers(second) == {"3": ("LS3:14", "R3:A1")}


def test_a_removed_row_leaves_its_number_unused(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    build_and_write(path, rows(1, 2))
    second = build_and_write(path, rows(2, 3))
    # LS1's row is gone. Its number 1 stays in the lock, and LS3 gets 3, not 1.
    assert numbers(second) == {"LS2:14": "2", "LS3:14": "3"}
    lock = (tmp_path / "ferrule.lock").read_text(encoding="utf-8")
    assert lock.endswith('\n[removed]\n"1" = ["LS1:14", "R1:A1"]\n')
    third = build_and_write(path, rows(1, 2, 3))
    assert numbers(third) == {"LS1:14": "1", "LS2:14": "2", "LS3:14": "3"}


@pytest.mark.parametrize("order", [(1, 2, 3), (3, 2, 1)])
@pytest.mark.parametrize("left", ["LS2.no", 'LS2.no("7")', None])
def test_a_number_that_a_row_dropped_is_never_used_again(
    tmp_path: Path, left: str | None, order: tuple[int, ...]
) -> None:
    path = tmp_path / "panel.py"

    def built_with(ls2: str | None, *new: int) -> dict[str, str | None]:
        which = [n for n in order if n in (1, *new) or (n == 2 and ls2)]
        text = rows(*which).replace("wire(LS1.no)", 'wire(LS1.no("1"))')
        return numbers(build_and_write(path, text.replace("wire(LS2.no)", f"wire({ls2})")))

    assert built_with('LS2.no("50")') == {"LS1:14": "1", "LS2:14": "50"}
    # The row then writes no number, writes 7, or is gone. The new row LS3 comes a build later.
    built_with(left)
    found = built_with(left, 3)
    assert found.pop("LS1:14") == "1"
    if left == 'LS2.no("7")':
        assert found.pop("LS2:14") == "7"
    assert sorted(found.values(), key=str) == [str(51 + n) for n in range(len(found))]
    assert found["LS3:14"]


def test_a_number_that_a_person_edited_in_the_lock_is_never_used_again(tmp_path: Path) -> None:
    path, lock = tmp_path / "panel.py", tmp_path / "ferrule.lock"
    build_and_write(path, rows(1))
    text = lock.read_text(encoding="utf-8")
    lock.write_text(text.replace('"1" = [', '"1A" = ['), encoding="utf-8")
    assert numbers(build_and_write(path, rows(1, 2))) == {"LS1:14": "1A", "LS2:14": "2"}


def test_a_person_frees_a_number_by_two_lines_of_the_lock(tmp_path: Path) -> None:
    path, lock = tmp_path / "panel.py", tmp_path / "ferrule.lock"
    build_and_write(path, rows(1, 2))
    text = lock.read_text(encoding="utf-8").replace('"2" = ["LS2:14", "R2:A1"]\n', "")
    lock.write_text(text, encoding="utf-8")
    assert numbers(build_and_write(path, rows(1, 2)))["LS2:14"] == "3"
    lock.write_text(text.replace('highest_used = "2"\n', ""), encoding="utf-8")
    assert numbers(build_and_write(path, rows(1, 2)))["LS2:14"] == "2"


def test_a_derived_number_follows_the_highest_written_one(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    built = build_and_write(path, rows(1, 2).replace("wire(LS1.no)", 'wire(LS1.no("40"))'))
    assert numbers(built) == {"LS1:14": "40", "LS2:14": "41"}


def test_a_hand_edit_that_contradicts_the_sheets(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    build_and_write(path, rows(1, 2).replace("wire(LS1.no)", 'wire(LS1.no("40"))'))
    lock = tmp_path / "ferrule.lock"
    text = lock.read_text(encoding="utf-8")
    lock.write_text(text + '"7" = ["LS1:14"]\n"8" = ["R1:A2"]\n', encoding="utf-8")
    line = len(text.splitlines()) + 1
    built = ferrule.build(ferrule.record(path))
    # The number in the row names the point. The lock's 7 stays reserved.
    finding = found(built.findings, "lock-renumbered", path, 14)
    assert finding.level == "warning"
    assert finding.message == (
        "The row numbers the point 40, and the lock numbers it 7. 7 stays unused."
    )
    assert [Path(f.where.file).name for f in finding.frames] == ["panel.py", "ferrule.lock"]
    assert finding.hint == (
        "to keep 7, remove 40 from the row; to keep 40, delete the entry with "
        f'ferrule unlock "{path}" --table numbers "7"'
    )
    finding = found(built.findings, "lock-contradicts", lock, line + 1)
    assert finding.level == "error"
    assert finding.message == "R1:A2 is on the rail DC_0V"
    assert caret_text(finding) == "R1:A2"
    command = f'ferrule unlock "{path}" --table numbers "8"'
    assert finding.hint == f"delete the entry with {command}"


def test_a_number_written_on_a_locked_point(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    build_and_write(path, rows(1, 2, 3))
    built = build_and_write(path, rows(1, 2, 3).replace("wire(LS2.no)", 'wire(LS2.no("50"))'))
    assert [(f.code, f.level) for f in built.findings] == [("lock-renumbered", "warning")]
    assert numbers(built) == {"LS1:14": "1", "LS2:14": "50", "LS3:14": "3"}
    assert ferrule.new_numbers(built) == {}
    text = rows(1, 2, 3).replace("wire(LS2.no)", 'wire(LS2.no("50"))')
    built = build_and_write(path, text.replace("wire(LS3.no)", "wire(LS3.no, R1.contact)"))
    # The lock keeps 2 under [removed], and the next number follows 50.
    assert ferrule.new_numbers(built) == {"51": ("R1:14", "R3:A1")}


def test_a_hand_edit_renumbers_a_point(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    build_and_write(path, rows(1, 2))
    lock = tmp_path / "ferrule.lock"
    lock.write_text(
        lock.read_text(encoding="utf-8").replace('"2" = ["LS2:14", "R2:A1"]', '"9" = ["R2:A1"]'),
        encoding="utf-8",
    )
    built = build_and_write(path, rows(1, 2, 3))
    assert built.findings == []
    assert numbers(built) == {"LS1:14": "1", "LS2:14": "9", "LS3:14": "10"}


def test_two_numbers_that_a_person_set_for_one_wire(tmp_path: Path) -> None:
    path, lock = tmp_path / "panel.py", tmp_path / "ferrule.lock"
    lock.write_text('[numbers]\n"1" = ["LS1:14"]\n"5" = ["R1:A1"]\n', encoding="utf-8")
    # The first entry gives the number, and the other one leaves the lock.
    built = build_and_write(path, rows(1, 2))
    assert numbers(built) == {"LS1:14": "1", "LS2:14": "6"}
    (two,) = [f for f in built.findings if f.code.startswith("lock-")]
    assert (two.code, two.level) == ("lock-renumbered", "warning")
    assert two.message == (
        "The lock has two numbers for the wire at R1:A1, 5 and 1. The wire is 1."
    )
    assert two.hint == (
        "if the markers there say 5, change them to 1 once `ferrule lock` has run. Or, to have 5 on "
        'the wire, write "5" = ["R1:A1"] under [numbers], in place of any other entry of 5 there'
    )
    again = build_and_write(path, rows(1, 2))
    assert numbers(again) == numbers(built)
    assert "lock-renumbered" not in {f.code for f in again.findings}
    # The hint works after the build that printed it.
    text = lock.read_text(encoding="utf-8")
    lock.write_text(text.replace("[numbers]\n", '[numbers]\n"5" = ["R1:A1"]\n'), encoding="utf-8")
    again = build_and_write(path, rows(1, 2))
    assert numbers(again) == {"LS1:14": "5", "LS2:14": "6"}
    assert "lock-renumbered" not in {f.code for f in again.findings}


def test_a_stale_lock_entry_is_a_warning(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    build_and_write(path, rows(1))
    lock = tmp_path / "ferrule.lock"
    text = lock.read_text(encoding="utf-8")
    lock.write_text(text + '"30" = ["LS9:14"]\n', encoding="utf-8")
    built = build_and_write(path, rows(1, 2))
    finding = found(built.findings, "lock-stale", lock, len(text.splitlines()) + 1)
    assert finding.level == "warning"
    assert "no device LS9" in finding.message
    # The stale number stays reserved.
    assert numbers(built) == {"LS1:14": "1", "LS2:14": "31"}


def test_a_lock_that_cannot_be_read_is_left_alone(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[numbers]\n"LS1:14" = \n', encoding="utf-8")
    built = build_and_write(path, rows(1))
    finding = found(built.findings, "lock-syntax", lock, 2)
    assert finding.message.startswith("not valid TOML")
    assert "correct the line" in finding.hint
    assert lock.read_text(encoding="utf-8").endswith('"LS1:14" = \n')


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ('[numbers]\n"LS1:14" = "é"\n'.encode("cp1252"), 2),
        ('\ufeff[numbers]\n"LS1:14" = "'.encode() + b'\xff"\n', 2),
        ('[numbers]\n"LS1:14" = "7"\n'.encode("utf-16"), 1),
        (b'[numbers]\r"LS1:14" = "\xe9"\r', 2),
    ],
    ids=["cp1252", "after a byte order mark", "utf-16", "cr line ends"],
)
def test_a_lock_that_is_not_utf_8_is_left_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: bytes, line: int
) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_bytes(text)
    built = build_and_write(path, rows(1))
    finding = found(built.findings, "lock-syntax", lock, line)
    assert finding.message == "not UTF-8 text"
    assert "save the file as UTF-8" in finding.hint
    assert main(["build", str(path)]) == 1
    assert "not UTF-8 text" in capsys.readouterr().out
    assert lock.read_bytes() == text


def test_an_old_list_that_is_not_utf_8_is_replaced(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(rows(1, 2, 3), encoding="utf-8")
    assert main(["build", str(path)]) == 0
    wires = tmp_path / "panel.wires.csv"
    text = wires.read_bytes()
    wires.write_bytes(text + b"\xe9\n")
    assert main(["build", str(path)]) == 0
    assert wires.read_bytes() == text
    # A build that changes nothing writes no file.
    capsys.readouterr()
    assert main(["build", str(path)]) == 0
    assert "Wrote" not in capsys.readouterr().out


def test_a_lock_value_that_is_not_a_number(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_text('[numbers]\n"LS1:14" = true\n', encoding="utf-8")
    built = build_and_write(path, rows(1))
    finding = found(built.findings, "lock-value", lock, 2)
    assert '"27" = ["LS1:14"]' in finding.hint


def declared(text: str, declaration: str) -> str:
    """Return the drawing *text* with *declaration* on line 2, under `from ferrule import *`."""
    return text.replace("from ferrule import *\n", f"from ferrule import *\n{declaration}\n", 1)


def test_a_project_declaration_names_the_project(tmp_path: Path) -> None:
    built = build_and_write(
        tmp_path / "panel.py", declared(rows(1, 2, 3), 'Project("Line 3 Panel")')
    )
    assert built.project == "Line 3 Panel"
    assert built.findings == []


def test_without_a_project_declaration_the_name_is_the_file_stem(tmp_path: Path) -> None:
    built = build_and_write(tmp_path / "panel.py", rows(1))
    assert built.project == "panel"


def test_a_second_project_declaration_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    text = declared(rows(1), 'Project("Panel")\nProject("Other")')
    project = ferrule.record(path, source=text)
    finding = found(project.findings, "project-twice", path, 3)
    assert finding.message == "The project is declared twice."
    assert [f.where.line for f in finding.frames] == [3, 2]
    assert project.name == "Panel"


def test_an_unknown_lock_key_is_a_warning_and_the_numbers_still_read(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_text('# kept\nlater = "x"\n\n[numbers]\n"7" = ["LS1:14"]\n', encoding="utf-8")
    built = build_and_write(path, rows(1, 2, 3))
    assert [(f.code, f.level) for f in built.findings] == [("lock-unknown", "warning")]
    finding = found(built.findings, "lock-unknown", lock, 2)
    assert "'later'" in finding.message
    assert finding.hint == "remove it, or update ferrule"
    assert numbers(built) == {"LS1:14": "7", "LS2:14": "8", "LS3:14": "9"}


@pytest.mark.parametrize("header", ["[other]", "[other.inner]", "[[other]]", '["other"]'])
def test_an_unknown_lock_table_is_reported_at_its_header(tmp_path: Path, header: str) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    text = f'[numbers]\n"7" = ["LS1:14"]\n\n{header}\nx = 1\n'
    lock.write_text(text, encoding="utf-8")
    built = build_and_write(path, rows(1, 2, 3))
    finding = found(built.findings, "lock-unknown", lock, 4)
    assert "'other'" in finding.message


def test_new_entries_go_at_the_end_of_the_numbers_table(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_text(
        '# kept\n# set by hand\n\n[numbers]\n"1" = ["LS1:14"]  # kept too\n\n[later]\n',
        encoding="utf-8",
    )
    build_and_write(path, rows(1, 2))
    assert lock.read_text(encoding="utf-8") == (
        '# kept\n# set by hand\n\nhighest_used = "2"\n\n'
        '[numbers]\n"1" = ["LS1:14", "R1:A1"]  # kept too\n"2" = ["LS2:14", "R2:A1"]\n\n[later]\n'
    )


@pytest.mark.parametrize(
    "header", ["[numbers]  # hand edits below", "[ numbers ]", "['numbers']", '["numbers"]']
)
def test_new_entries_go_under_any_numbers_header(tmp_path: Path, header: str) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_text(f'# set by hand\n{header}\n"1" = ["LS1:14"]\n', encoding="utf-8")
    assert ferrule.new_numbers(build_and_write(path, rows(1, 2))) == {"2": ("LS2:14", "R2:A1")}
    assert lock.read_text(encoding="utf-8").endswith(
        f'{header}\n"1" = ["LS1:14", "R1:A1"]\n"2" = ["LS2:14", "R2:A1"]\n'
    )
    # A second build reads the file back and has nothing to add.
    second = build_and_write(path, rows(1, 2))
    assert [f.code for f in second.findings if f.where.file == str(lock)] == []
    assert ferrule.new_numbers(second) == {}


@pytest.mark.parametrize(
    "text",
    [
        '# set by hand\nnumbers = { "1" = ["LS1:14"] }\n',
        '# set by hand\nnumbers."1" = ["LS1:14"]\n',
    ],
)
def test_a_lock_the_build_cannot_add_to_is_left_alone(tmp_path: Path, text: str) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_text(text, encoding="utf-8")
    path.write_text(rows(1, 2), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert numbers(built) == {"LS1:14": "1", "LS2:14": "2"}
    finding = found(built.findings, "lock-layout", lock, 2)
    # The entry of LS1's wire lacks R1:A1, and LS2's wire has no entry.
    assert finding.message == "can't write 2 numbers here"
    assert "[numbers] header" in finding.hint
    assert ferrule.write_lock(built) is False
    assert lock.read_text(encoding="utf-8") == text


def test_a_lock_entry_the_build_skips_is_never_written_twice(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    text = '# set by hand\n[numbers]\n"LS1:14" = true\n'
    lock.write_text(text, encoding="utf-8")
    built = build_and_write(path, rows(1, 2))
    found(built.findings, "lock-value", lock, 3)
    assert ferrule.write_lock(built) is False
    assert lock.read_text(encoding="utf-8") == text


def test_a_lock_saved_with_a_byte_order_mark(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    lock = tmp_path / "ferrule.lock"
    lock.write_text('# set by hand\n[numbers]\n"7" = ["LS1:14"]\n', encoding="utf-8-sig")
    built = build_and_write(path, rows(1, 2, 3))
    assert built.findings == []
    assert numbers(built) == {"LS1:14": "7", "LS2:14": "8", "LS3:14": "9"}


# ── mounting ──────────────────────────────────────────────────────

MOUNT = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac"); PE = Rail.earth("PE")
with MAIN:
    OL1 = Overload("OL1").spare("95", "96", "97", "98")
    C1 = Contactor("C1").mount(OL1).spare("A1", "A2")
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
    assert without_ratings(built.findings) == []
    assert [(w.number, w.start, w.end) for w in built.wires if "C1:" in str(w.start)] == []
    assert printed(
        [(w.number, w.start, w.end) for w in built.wires if str(w.start).startswith("OL1:")]
    ) == [
        ("1", "OL1:2T1", "MTR1:T1"),
        ("2", "OL1:4T2", "MTR1:T2"),
        ("3", "OL1:6T3", "MTR1:T3"),
    ]
    assert [printed(p.pins) for p in built.points if not p.wired] == [
        ("C1:2T1", "OL1:1L1"),
        ("C1:4T2", "OL1:3L2"),
        ("C1:6T3", "OL1:5L3"),
    ]


# ── what a device type declares ───────────────────────────────────

MISFIT = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
with MAIN:
    LS1 = LimitSwitch("LS1")
    C1 = Contactor("C1").mount(LS1).pin(Return, DC_0V).spare("1L1", "3L2", "5L3", "2T1", "4T2", "6T3")
with Sheet("S"):
    with power(DC_24V):
        with wire(LS1.no): load(C1)
"""


def test_a_mounted_device_with_no_face(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, MISFIT, "panel.py")
    assert [f.code for f in built.errors] == ["mount-misfit"]
    finding = found(built.findings, "mount-misfit", path, 7)
    assert finding.message == "fits no face of C1"
    assert caret_text(finding) == "LS1"
    assert finding.hint == (
        "remove LS1 from C1.mount() and wire it in rows, because LimitSwitch has no face"
    )


TYPES = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Attach, Contact, Jumper, Through


@dataclass(kw_only=True)
class TwoPole(Device):
    poles = Through(("1L1", "2T1"), ("3L2", "4T2"))
    top = Attach("1L1", "3L2", kind="iec-3p-load", plug=True)


@dataclass(kw_only=True)
class AuxHost(Contactor):
    side = Attach(kind="aux-side")


@dataclass(kw_only=True)
class AuxBlock(Device):
    contact = Contact(no=("13", "14"))
    side = Attach(kind="aux-side", plug=True)


@dataclass(kw_only=True)
class SeriesBreaker(Device):
    poles = Through(("1", "2"), ("3", "4"))
    link = Jumper("2", "3")


MAIN = Location("Main")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac"); PE = Rail.earth("PE")
DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
"""


def test_attachment_points_with_different_pin_counts(tmp_path: Path) -> None:
    text = TYPES + (
        "with MAIN:\n"
        '    OL1 = TwoPole("OL1")\n'
        '    C1 = Contactor("C1").mount(OL1).spare("A1", "A2", "2T1", "4T2", "6T3")\n'
        '    MTR1 = Motor("MTR1").pin(Earth, PE)\n'
        'with Sheet("S"):\n'
        "    with power(L1, L2, L3):\n"
        "        with wire(C1, OL1): load(MTR1)\n"
    )
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "mount-misfit", path, 36)
    assert finding.message == "iec-3p-load has 2 pins on OL1 and 3 on C1"
    assert caret_text(finding) == "OL1"
    assert finding.hint == "list the same number of pins in both iec-3p-load faces"


FITS = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Attach, Contact, Jumper, Through

POLES = (("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3"))


@dataclass(kw_only=True)
class TwoWays(Device):
    poles = Through(*POLES)
    top = Attach("1L1", "3L2", "5L3", kind="iec-3p-load", plug=True)
    side = Attach("2T1", "4T2", "6T3", kind="iec-3p-load", plug=True)


@dataclass(kw_only=True)
class FarJumper(Device):
    poles = Through(*POLES)
    top = Attach("1L1", "3L2", "5L3", kind="iec-3p-load", plug=True)
    link = Jumper("2T1", "top:X9")


@dataclass(kw_only=True)
class WideJumper(Device):
    poles = Through(*POLES)
    top = Attach("1L1", "3L2", "5L3", kind="iec-3p-load", plug=True)
    link = Jumper("2T1", "top:coil")


with Location("Main"):
    X1 = {fitted}("X1")
    H1 = {host}("H1").mount(X1)
"""


@pytest.mark.parametrize(
    ("fitted", "host", "message", "hint"),
    [
        (
            "TwoWays",
            "Contactor",
            "fits H1 in 2 ways",
            "change the kinds so that one face of TwoWays fits one face of Contactor",
        ),
        (
            "FarJumper",
            "Contactor",
            "H1 has no pin X9 for the jumper of X1",
            "mount X1 on a device with a pin X9",
        ),
        (
            "WideJumper",
            "Contactor",
            "coil names 2 pins of H1, and the jumper of X1 lands on one",
            "name one pin of H1 in WideJumper.link",
        ),
    ],
    ids=["two ways", "jumper pin", "jumper part"],
)
def test_a_fitted_device_that_its_host_cannot_take(
    tmp_path: Path, fitted: str, host: str, message: str, hint: str
) -> None:
    text = FITS.replace("{fitted}", fitted).replace("{host}", host)
    path, built = build_text(tmp_path, text, "panel.py")
    line = text.splitlines().index(f'    H1 = {host}("H1").mount(X1)') + 1
    finding = found(built.findings, "mount-misfit", path, line)
    assert finding.message == message
    assert caret_text(finding) == "X1"
    assert finding.hint == hint
    # The misfit covers the fitted device, so it is not reported as unused.
    assert "device-unused" not in [f.code for f in built.findings if f.where.line == line - 1]


OWN_HOST = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Attach, Load, Through


@dataclass(kw_only=True)
class DCContactor(Device):
    magnet = Load("A1", Return("A2"), default=True)
    poles = Through(("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3"), default=True)
    load = Attach("2T1", "4T2", "6T3", kind="iec-3p-load")


L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N", volts="480y/277vac")
PE = Rail.earth("PE")
with Location("Main"):
    OL1 = Overload("OL1").spare("97", "98")
    C1 = DCContactor("C1").mount(OL1).pin(Return, N)
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(C1, OL1): load(MTR1)
    with power(L1):
        with wire(OL1.trip.nc): load(C1)
"""


def test_an_overload_on_a_host_with_no_option_and_no_coil_part(tmp_path: Path) -> None:
    # The host has no single_phase option, so it has the option off. It has no
    # part named coil, so the trip contact guards nothing on it.
    _, built = build_text(tmp_path, OWN_HOST, "panel.py")
    assert without_ratings(built.findings) == []
    assert [w for w in built.wires if w.kind == "jumper"] == []


AUX = (
    TYPES
    + """\
with MAIN:
    AUX1 = AuxBlock("AUX1")
    C1 = AuxHost("C1").mount(AUX1).spare("A1", "A2", "1L1", "3L2", "5L3", "2T1", "4T2", "6T3")
    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")
with Sheet("S"):
    with power(DC_24V):
        with wire(AUX1.contact): load(R1)
"""
)


def test_an_attachment_point_with_no_pins_fits_mechanically(tmp_path: Path) -> None:
    # The block's type does not set parts_on_host, so the block keeps its own tag.
    _, built = build_text(tmp_path, AUX, "panel.py")
    assert built.findings == []
    assert [printed(p.pins) for p in built.points if not p.wired] == []
    assert ("DC_24V", "DC_24V", "AUX1:13") in printed(
        [(w.number, w.start, w.end) for w in built.wires]
    )


SERIES = (
    TYPES
    + """\
with MAIN:
    CB1 = SeriesBreaker("CB1")
    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")
with Sheet("S"):
    with power({lines}):
        with wire(CB1): load(R1)
"""
)


def test_a_jumper_that_a_type_declares_carries_a_line_through_two_poles(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, SERIES.format(lines="DC_24V"), "panel.py")
    assert built.findings == []
    assert printed([(w.kind, w.number, w.start, w.end, w.line) for w in built.wires])[:3] == [
        ("wire", "DC_24V", "DC_24V", "CB1:1", 39),
        ("jumper", "1", "CB1:2", "CB1:3", 39),
        ("wire", "2", "CB1:4", "R1:A1", 39),
    ]


def test_a_row_with_a_line_for_each_jumpered_pole(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, SERIES.format(lines="L1, L2"), "panel.py")
    finding = found(built.findings, "line-count", path, 39)
    assert finding.message == "takes 1 line through its jumpers, and the row brings 2"
    assert finding.hint == "start the row from 1 line and write the other side in ret="


LINKED = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Jumper, Through


@dataclass(kw_only=True)
class InputLinked(Device):
    poles = Through(("1", "2"), ("3", "4"))
    feed = Jumper("1", "3")


@dataclass(kw_only=True)
class Parallel(InputLinked):
    tie = Jumper("2", "4")


MAIN = Location("Main")
DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
with MAIN:
    CB1 = {device}
    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")
with Sheet("S"):
    with power(DC_24V):
        with wire(CB1) as OUT: ...
    with power(OUT): load(R1)
"""
INPUT_LINKED = LINKED.format(device='InputLinked("CB1").spare("4")')
PARALLEL = LINKED.format(device='Parallel("CB1")')


@pytest.mark.parametrize(
    ("text", "leaves"), [(INPUT_LINKED, "CB1:2"), (PARALLEL, "CB1:2")], ids=["inputs", "parallel"]
)
def test_poles_whose_inputs_a_jumper_links_take_one_line(
    tmp_path: Path, text: str, leaves: str
) -> None:
    _, built = build_text(tmp_path, text, "panel.py")
    assert built.findings == []
    wires = printed([(w.kind, w.start, w.end) for w in built.wires if w.number != "DC_0V"])
    assert wires[:2] == [("wire", "DC_24V", "CB1:1"), ("jumper", "CB1:1", "CB1:3")]
    assert ("wire", leaves, "R1:A1") in wires
    assert printed(built.point("DC_24V").pins[:2]) == ("CB1:1", "CB1:3")


# The type's own jumper ties the coil's return to a contact, or to an output.
JUMPERED_RETURN = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Jumper, Load, Source
class Jmp(Device):
    coil = Load("A1", Return("A2"), default=True)
    contact = Contact(no=("3", "4"))
    link = Jumper("A2", "3")
class Supplied(Device):
    coil = Load("A1", Return("A2"), default=True)
    out = Source("V")
    link = Jumper("A2", "V")
MAIN = Location("Main")
P, N1, N2 = Rail.supply("P", "N1", "N2", volts="24vac")
with MAIN:
    TS1 = TempSwitch("TS1")
    R1 = ControlRelay("R1").pin(Return, P).spare("contact")
    K = {device}
with Sheet("S"):
    with power(P): load(K)
    with power(N1):
        with wire(TS1.nc{through}) as RET: ...
    with power(RET): load(R1)
{after}"""


def jumpered_return(after: str, device: str = 'Jmp("K").spare("4")', through: str = "") -> str:
    return JUMPERED_RETURN.format(device=device, through=through, after=after)


JUMPERED_RETURNS = {
    "as point": jumpered_return('K.pin("3", RET)\n'),
    "rail": jumpered_return('K.pin("3", N1)\n'),
    "both ends": jumpered_return('K.pin("3", RET).pin(Return, RET)\n'),
    "two points": jumpered_return('K.pin("3", N1).pin(Return, N2)\n'),
    "row": jumpered_return("K.pin(Return, N1)\n", 'Jmp("K")', ", K.contact"),
    "source": jumpered_return("K.pin(Return, N1)\n", 'Supplied("K")'),
    "same source": jumpered_return("K.pin(Return, K.out)\n", 'Supplied("K")'),
}


@pytest.mark.parametrize(
    ("case", "end", "findings"),
    [
        ("as point", ["TS1:12"], []),
        ("rail", ["N1"], []),
        # Each .pin() adds a wire to TS1:12, and R1 adds the third. K's jumper joins K:3 and
        # K:A2, so the build chains the wires through R1 and the jumper.
        ("both ends", ["TS1:12"], ["TS1:12 is chained to R1:A1, K:3, K:A2."]),
        ("same source", [], []),
    ],
)
def test_a_pin_places_the_point_that_a_jumper_ties(
    tmp_path: Path, case: str, end: list[str], findings: list[str]
) -> None:
    _, built = build_text(tmp_path, JUMPERED_RETURNS[case], "panel.py")
    assert [f.message for f in built.findings] == findings
    # A chained wire counts by the ends that the rows draw.
    drawn = printed([w.drawn or (w.start, w.end) for w in built.wires if w.kind == "wire"])
    assert [start for start, stop in drawn if stop == "K:3"] == end


def test_two_pins_on_the_ends_of_a_jumper(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, JUMPERED_RETURNS["two points"], "panel.py")
    assert [f.message for f in built.findings] == [
        "K joins 3 and A2 inside, and two .pin()s put them on N1 and on N2, so they are on neither."
    ]
    # Neither .pin() stands, so the jumper is on no rail.
    point = next(p for p in built.points if "K:A2" in printed(p.pins))
    assert (point.rails, set(printed(point.pins))) == ((), {"K:A2", "K:3"})


@pytest.mark.parametrize(("case", "other"), [("row", "TS1:12"), ("source", "K:V")])
def test_a_pin_that_disagrees_across_a_jumper(tmp_path: Path, case: str, other: str) -> None:
    _, built = build_text(tmp_path, JUMPERED_RETURNS[case], "panel.py")
    assert [(f.code, f.message) for f in built.findings if f.code != "bypassed"] == [
        ("pin-two-points", f"K:A2 is already on {other}")
    ]


# Line 2 runs through the jumper from 4T2 to 5L3, and no row lands on either end.
SINGLE_PINNED = {
    pin: SINGLE.format(option=", single_phase=True")
    + f"{pin.partition(':')[0]}.pin({label!r}, L1)\n"
    for pin, label in (("C1:5L3", "5L3"), ("OL1:4T2", "4T2"))
}


@pytest.mark.parametrize(("pin", "other"), [("C1:5L3", "OL1:4T2"), ("OL1:4T2", "C1:5L3")])
def test_a_pin_on_a_jumper_that_a_row_runs_through(tmp_path: Path, pin: str, other: str) -> None:
    _, built = build_text(tmp_path, SINGLE_PINNED[pin], "panel.py")
    assert [(f.code, f.message) for f in built.findings] == [
        ("pin-two-points", f"{pin} is already on {other}")
    ]


# The contactor's option adds the jumper, and here it is off, so no row can cross it.
@pytest.mark.parametrize(("pin", "label"), [("C1:5L3", "5L3"), ("OL1:4T2", "4T2")])
def test_a_pin_stays_where_an_option_adds_no_jumper(tmp_path: Path, pin: str, label: str) -> None:
    text = SINGLE.format(option="") + f"{pin.partition(':')[0]}.pin({label!r}, L1)\n"
    _, built = build_text(tmp_path, text, "panel.py")
    # The row reports its missing line. The .pin() is no mistake, and nothing joins the pins.
    assert [f.code for f in built.findings] == ["line-count"]
    assert ("L1", pin) in printed([(w.start, w.end) for w in built.wires])
    point = next(p for p in built.points if pin in printed(p.pins))
    assert not {"C1:5L3", "OL1:4T2"} <= set(printed(point.pins))


def test_a_trip_contact_in_no_row_is_not_in_series(tmp_path: Path) -> None:
    path, built = build_text(
        tmp_path,
        tumbler(
            (103, '"OL1", "RotateTOR")', '"OL1", "RotateTOR").spare("95", "96")'),
            (192, ', OL1.trip.nc("17")', ""),
        ),
    )
    finding = found(built.findings, "guard-not-in-series", path, 103)
    assert finding.level == "warning"
    assert finding.message == "OL1.trip.nc is not in series with C1.coil"
    assert caret_text(finding) == 'TK26E_005("OL1", "RotateTOR")'
    assert finding.hint == (
        "put OL1.trip.nc in series with C1.coil: with wire(..., OL1.trip.nc): load(C1.coil)"
    )


def test_a_trip_contact_on_its_no_side_is_not_in_series(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, tumbler((192, 'OL1.trip.nc("17")', 'OL1.trip.no("17")')))
    assert [f.code for f in built.errors] == []
    finding = found(built.findings, "guard-not-in-series", path, 192)
    assert finding.level == "warning"
    assert caret_text(finding) == 'OL1.trip.no("17")'


GUARD = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
L1, N = Rail.supply("L1", neutral="N", volts="120vac")
with MAIN:
    OL1 = Overload("OL1").spare("97", "98", "2T1", "4T2", "6T3")
    C1 = Contactor("C1").mount(OL1).spare("1L1", "3L2", "5L3"){ret}
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
"""
BYPASS = (
    GUARD.format(ret=".pin(Return, N)")
    + """\
with Sheet("S"):
    with power(L1):
        with wire(LS1.no, Or(OL1.trip.nc, LS2.no)): load(C1)
"""
)
RETURN_SIDE = (
    GUARD.format(ret="").replace('    LS2 = LimitSwitch("LS2")\n', "")
    + """\
with Sheet("S1"):
    with power(L1):
        with wire(LS1.no): load(C1)
with Sheet("S2"):
    with power(N):
        with wire(OL1.trip.nc) as C1_RET: ...
    C1.pin(Return, C1_RET)
"""
)


def test_a_contact_in_parallel_with_the_trip_contact_bypasses_it(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, BYPASS, "panel.py")
    finding = found(built.findings, "guard-not-in-series", path, 12)
    assert finding.message == "OL1.trip.nc is not in series with C1.coil"
    assert caret_text(finding) == "OL1.trip.nc"


def test_a_trip_contact_on_the_return_side_on_another_sheet_is_in_series(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, RETURN_SIDE, "panel.py")
    assert built.findings == []


PIN_GUARD = """from dataclasses import dataclass
from ferrule.parts import Contact


@dataclass(kw_only=True)
class PinOverload(Overload):
    trip = Contact(nc=("95", "96"), no=("97", "98"), symbol="overload_contact", guards="top:A1")


"""


def test_a_guard_names_a_pin_of_the_host_the_way_pin_reads_a_name(tmp_path: Path) -> None:
    text = BYPASS.replace('Overload("OL1")', 'PinOverload("OL1")').replace(
        "MAIN = ", PIN_GUARD + "MAIN = "
    )
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "guard-not-in-series", path, 21)
    assert finding.message == "OL1.trip.nc is not in series with A1 of C1"
    assert finding.hint == "put OL1.trip.nc in series with A1 of C1"


# ── a coil whose contacts are never used ────────────────────────────────

# CR3's coil is in a row. Each case says how CR3's contact is used, if at all.
UNREAD = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Load


@dataclass(kw_only=True)
class FormC(Device):
    coil = Load("A1", Return("A2"), default=True)
    contact = Contact(no=("11", "14"), nc=("11", "12"), default=True)


@dataclass(kw_only=True)
class SharedCommon(Device):
    coil = Load("A1", Return("A2"), default=True)
    contact = Contact(no=("A2", "14"))


MAIN = Location("Main")
DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
with MAIN:
    LS1 = LimitSwitch("LS1")
    CR3 = FormC("CR3").pin(Return, DC_0V){decl}
    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")
    LS2 = LimitSwitch("LS2")
with Sheet("S"):
    with power(DC_24V):
        with wire(LS1.no): load(CR3)
{rows}"""
CR3_LINE = 24
R1_ROW = "        with wire(LS2.no): load(R1)\n"
NEVER_READ = UNREAD.format(decl="", rows=R1_ROW)
SEVERAL_UNREAD = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
with MAIN:
    M1 = Contactor("M1", aux="NO").pin(Return, DC_0V)
with Sheet("S"):
    with power(DC_24V): load(M1)
"""
# Each way that a row uses CR3's contact, or a declaration names it: (decl, rows).
READ = {
    "plain name": ("", "        with wire(LS2.no, CR3.contact.no): load(R1)\n"),
    ".nc": ("", "        with wire(LS2.no, CR3.contact.nc): load(R1)\n"),
    "bare name": ("", "        with wire(LS2.no, CR3.no): load(R1)\n"),
    "Or": ("", "        with wire(Or(LS2.no, CR3.contact.no)): load(R1)\n"),
    "named point": (
        "",
        "        with wire(CR3.contact.no) as RUN: ...\n    with power(RUN):\n" + R1_ROW,
    ),
    "other sheet": (
        "",
        'with Sheet("T"):\n    with power(DC_24V):\n        with wire(LS2.no, CR3.contact.no): load(R1)\n',
    ),
    ".pin()": ('.pin("11", DC_24V)', R1_ROW),
    ".spare() on the part": ('.spare("contact")', R1_ROW),
    ".spare() on one pin": ('.spare("12")', R1_ROW),
    ".spare() on the device": (".spare()", R1_ROW),
}


def test_a_coil_whose_contacts_are_never_used(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, NEVER_READ, "panel.py")
    finding = found(built.findings, "contacts-unused", path, CR3_LINE)
    assert finding.level == "warning"
    assert finding.message == "CR3.coil is in a row, and CR3.contact is in none"
    assert caret_text(finding) == 'FormC("CR3")'
    assert finding.hint == (
        'use CR3.contact.no or CR3.contact.nc in a row, or declare CR3.spare("contact") if it stays unwired'
    )
    # The pins of the contact have no finding of their own.
    assert codes(built) == [("contacts-unused", CR3_LINE)]


def test_a_device_with_several_parts_never_used_gets_one_warning(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, SEVERAL_UNREAD, "panel.py")
    finding = found(built.findings, "contacts-unused", path, 6)
    assert [f.code for f in built.findings].count("contacts-unused") == 1
    assert finding.message == "M1.coil is in a row, and M1.poles and M1.aux are in none"
    assert caret_text(finding) == 'Contactor("M1", aux="NO")'
    assert finding.hint == (
        'use one of them in a row, or declare M1.spare("poles", "aux") if they stay unwired'
    )


@pytest.mark.parametrize(("decl", "rows"), list(READ.values()), ids=list(READ))
def test_a_contact_used_or_marked_spare_gets_no_warning(
    tmp_path: Path, decl: str, rows: str
) -> None:
    _, built = build_text(tmp_path, UNREAD.format(decl=decl, rows=rows), "panel.py")
    assert "contacts-unused" not in [f.code for f in built.findings]


def test_a_contact_that_another_finding_covers_is_not_reported_again(tmp_path: Path) -> None:
    # CR3's contact has no NC side, so the recorder reports the row's .nc as no-nc.
    text = UNREAD.format(decl="", rows="        with wire(LS2.no, CR3.contact.nc): load(R1)\n")
    path = tmp_path / "panel.py"
    path.write_text(text.replace('FormC("CR3")', 'ControlRelay("CR3")'), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert [f.code for f in built.findings] == ["no-nc"]


def test_a_pin_that_the_coil_shares_does_not_use_the_contact(tmp_path: Path) -> None:
    # .pin(Return, DC_0V) lands A2, the contact's common, and is meant for the coil.
    text = NEVER_READ.replace('FormC("CR3")', 'SharedCommon("CR3")')
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "contacts-unused", path, CR3_LINE)
    assert finding.message == "CR3.coil is in a row, and CR3.contact is in none"


def test_a_device_whose_coil_is_in_no_row_is_not_reported(tmp_path: Path) -> None:
    # Only the .pin() uses CR3. Its unconnected pins are errors of their own.
    path, built = build_text(
        tmp_path, NEVER_READ.replace("with wire(LS1.no): load(CR3)", "load(R1)")
    )
    assert found(built.findings, "unconnected-pin", path, CR3_LINE)
    assert "contacts-unused" not in [f.code for f in built.findings]


AI2 = '.spare("tc[2]", "tc[3]", "tc[4]", "Common-1", "Common-2", "Common-3")'


@pytest.mark.parametrize("spare", ['"Common-2", ', ""], ids=["spare", "not marked"])
def test_joined_pins_share_the_point_of_the_one_that_is_wired(tmp_path: Path, spare: str) -> None:
    # A joined pin with no wire is a spare. Naming it in .spare() is allowed and not required.
    new = f'.pin("Common-1", DC_0V).spare({spare}"tc[2]", "tc[3]", "tc[4]")'
    _, built = build_text(tmp_path, tumbler((116, AI2, new)))
    assert [f.code for f in built.errors] == []
    pins = printed(built.point("0vdc").pins)
    assert {"AI2:Common-1", "AI2:Common-2", "AI2:Common-3"} <= set(pins)
    commons = printed(
        [(w.start, w.end) for w in built.wires if "AI2:Common" in f"{w.start} {w.end}"]
    )
    assert commons == [("0vdc", "AI2:Common-1")]
    assert {"AI2:Common-2", "AI2:Common-3"} <= set(printed(built.spares))
    assert "AI2:Common-1" not in printed(built.spares)


def test_a_wire_on_a_spare_joined_pin_is_reported(tmp_path: Path) -> None:
    new = '.pin(("Common-1", "Common-2"), DC_0V).spare("tc[2]", "tc[3]", "tc[4]", "Common-2")'
    path, built = build_text(tmp_path, tumbler((116, AI2, new)))
    finding = found(built.findings, "spare-connected", path, 116)
    assert finding.message == "AI2:Common-2 is connected"


BRIDGED = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Joins, Load, Pin


@dataclass(kw_only=True)
class Block(Device):
    bridged: bool = False
    coil = Load("A1", Return("A2"), default=True)
    extra = Pin("B2")

    def define(self):
        parts = super().define()
        if self.bridged:
            parts["bridge"] = Joins("A2", "B2")
        return parts


DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
with Location("Main"):
    K1 = Block("K1", bridged={bridged}).pin(Return, DC_0V)
with Sheet("S"):
    with power(DC_24V): load(K1)
"""


def test_a_type_joins_pins_by_its_options(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, BRIDGED.format(bridged=True), "panel.py")
    assert built.findings == []
    assert "K1:B2" in printed(built.point("DC_0V").pins)
    path, built = build_text(tmp_path, BRIDGED.format(bridged=False), "panel.py")
    assert [f.message for f in built.findings] == ["K1:B2 is unconnected"]


PORTS = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Joins, Port


@dataclass(kw_only=True)
class Switch(Device):
    a = Port("ETH1")
    b = Port("ETH2")
    switched = Joins("ETH1", "ETH2")


with Location("Main"):
    S1 = Switch("S1")
    S2 = Switch("S2")
c1 = Cable("c1", ends=(S1.a, S2.a))
c2 = Cable("c2", ends=(S1.b, S2.b))
"""


def test_joined_cable_ports_are_on_no_point(tmp_path: Path) -> None:
    # A cable joins its ports to no point, so the joined ports are not on two points.
    _, built = build_text(tmp_path, PORTS, "panel.py")
    assert built.findings == []
    assert built.points == []


def test_joined_pins_on_two_points(tmp_path: Path) -> None:
    new = '.pin("Common-1", DC_0V).pin("Common-3", DC_24V).spare("tc[2]", "tc[3]", "tc[4]", "Common-2")'
    path, built = build_text(tmp_path, tumbler((116, AI2, new)))
    assert [f.code for f in built.errors] == ["linked-apart"]
    finding = found(built.findings, "linked-apart", path, 116)
    assert (
        finding.problem == "AI2 joins Common-1 and Common-3 inside, and they are on 0vdc and 24vdc."
    )
    assert [caret_text(finding, i) for i in (0, 1)] == ["DC_0V", "DC_24V"]
    assert finding.hint == "connect Common-1 and Common-3 to one point"


# ── .pin() and rows ─────────────────────────────────────────────────────


def test_pin_two_points_names_the_one_pin_of_a_tuple(tmp_path: Path) -> None:
    edit = (109, '("C1", "C2", "C0")', '("C1", "C2", "C0", "V1")')
    path, built = build_text(tmp_path, tumbler(edit))
    finding = found(built.findings, "pin-two-points", path, 109)
    assert finding.message == "PLC1:V1 is already on 24vdc"
    assert "remove V1 from the .pin()" in finding.hint


def test_a_pin_that_a_row_and_a_pin_put_on_two_points(tmp_path: Path) -> None:
    text = rows(1, 2, 3).replace(
        'R1 = ControlRelay("R1").pin(Return, DC_0V)',
        'R1 = ControlRelay("R1").pin(Return, DC_0V).pin("A1", DC_24V)',
    )
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "pin-two-points", path, 6)
    assert finding.message == "R1:A1 is already on LS1:14"
    assert caret_text(finding) == "DC_24V"
    assert finding.hint == 'remove A1 from the .pin(), or change the connection to LS1["14"]'
    # The declaration adds no wire, so the fuse-bypass short is not built.
    assert ("DC_24V", "DC_24V", "R1:A1") not in printed(
        [(w.number, w.start, w.end) for w in built.wires]
    )


def test_two_rails_on_one_point(tmp_path: Path) -> None:
    text = rows(2, 3) + "    with power(DC_24V): load(R1)\n    with power(DC_0V): load(R1)\n"
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "rows-joined", path, 17)
    assert (
        finding.message == "These lines come from different points, and R1:A1 would connect them."
    )
    assert finding.hint == "start these lines from one point, or give each a load of its own"


TWO_SUPPLIES = """\
from ferrule import *
from ferrule.hardware.generic import Breaker, ControlRelay, PowerSupply
Project("P")
MAIN = Location("Panel")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE"); L0, N0 = Rail.supply("L0", neutral="N0", volts="120vac")
with MAIN:
    CB1, CB2 = Breaker("CB1", poles=3), Breaker("CB2", poles=3)
    PWS1 = PowerSupply("PWS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE)
    DC_24V, DC_0V = PWS1.pos("24vdc"), PWS1.neg("0vdc")
    PWS2 = PowerSupply("PWS2", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE).pin("-", DC_0V)
    DC_24B = PWS2.pos("24vdc-B")
    R1, R2 = (ControlRelay(tag).spare("contact") for tag in ("R1", "R2"))
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1): load(PWS1)
        with wire(CB2): load(PWS2)
    with power(DC_24V, ret=DC_0V): load(R1)
    with power(DC_24B, ret=DC_0V): load(R2)
"""


def test_two_supplies_may_share_a_minus(tmp_path: Path) -> None:
    path, built = build_text(tmp_path, TWO_SUPPLIES, "panel.py")
    assert [(f.code, f.level) for f in without_ratings(built.findings)] == [
        ("shared-minus", "info")
    ]
    note = found(built.findings, "shared-minus", path, 11)
    assert note.message == "0vdc (PWS1:-) and PWS2:- are one point"
    ends = printed({(w.start, w.end) for w in built.wires if w.number == "0vdc"})
    assert {("0vdc", "PWS2:-"), ("0vdc", "R1:A2"), ("0vdc", "R2:A2")} <= ends


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('.pin("-", DC_0V)', '.pin("-", DC_24V)', "shorts 24vdc (PWS1:+) and PWS2:-"),
        ('.pin("-", DC_0V)', '.pin("+", DC_24V)', "shorts 24vdc (PWS1:+) and PWS2:+"),
        ('.pin("-", DC_0V)', '.pin("-", N0)', "shorts PWS2:- and N0"),
    ],
)
def test_other_sources_may_not_be_one_point(
    tmp_path: Path, old: str, new: str, message: str
) -> None:
    text = TWO_SUPPLIES.replace(old, new)
    if "+" in new:
        text = text.replace('PWS2.pos("24vdc-B")', "DC_24V")
    _, built = build_text(tmp_path, text, "panel.py")
    assert [f.message for f in built.findings if f.code == "two-sources"] == [message]
    assert "shared-minus" not in [f.code for f in built.findings]


def test_a_shared_minus_with_one_name_lists_each_wire_once(tmp_path: Path) -> None:
    text = TWO_SUPPLIES.replace(
        'DC_24B = PWS2.pos("24vdc-B")', 'DC_24B, B0 = PWS2.pos("24vdc-B"), PWS2.neg("0vdc")'
    ).replace("power(DC_24B, ret=DC_0V)", "power(DC_24B, ret=B0)")
    _, built = build_text(tmp_path, text, "panel.py")
    assert [f.code for f in without_ratings(built.findings)] == ["shared-minus"]
    ends = sorted(
        tuple(sorted(printed((w.start, w.end)))) for w in built.wires if w.number == "0vdc"
    )
    assert ends == [("0vdc", "PWS1:-"), ("0vdc", "PWS2:-"), ("0vdc", "R1:A2"), ("0vdc", "R2:A2")]


def test_a_shared_minus_has_one_name(tmp_path: Path) -> None:
    text = TWO_SUPPLIES.replace(
        'DC_24B = PWS2.pos("24vdc-B")', 'DC_24B, B0 = PWS2.pos("24vdc-B"), PWS2.neg("0vdc-B")'
    ).replace("power(DC_24B, ret=DC_0V)", "power(DC_24B, ret=B0)")
    _, built = build_text(tmp_path, text, "panel.py")
    assert [f.code for f in built.findings] == ["shared-minus", "two-numbers"]


# PWS1's 0 V output is bonded to PE at line 6. The earth pins make PE the earth rail.
BOND = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
with MAIN: L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac"); PE = Rail.earth("PE")
with MAIN:
    PWS1 = PowerSupply("PWS1", phases=3).pin(Earth, PE).pin("-", PE)
    DC_24V, DC_0V = PWS1.pos("DC_24V"), PWS1.neg("DC_0V")
    HMI1 = HMI("HMI1").pin({Return: DC_0V, Earth: PE}).spare("ETH")
with Sheet("S"):
    with power(L1, L2, L3): load(PWS1)
    with power(DC_24V): load(HMI1)
"""


def test_a_supply_bonded_to_earth_is_info_and_keeps_its_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, built = build_text(tmp_path, BOND, "panel.py")
    assert [(f.code, f.level, f.where.line) for f in built.findings] == [("earth-bond", "info", 6)]
    assert built.findings[0].message == "DC_0V is bonded to PE"
    assert caret_text(built.findings[0]) == "PE"
    assert printed((built.point("DC_0V").rails, built.point("PE").rails)) == (("DC_0V",), ("PE",))
    assert "PWS1:-" in printed(built.point("DC_0V").pins)
    assert [(b.point, b.earth) for b in built.bonds] == [
        (built.point("DC_0V").id, built.point("PE").id)
    ]
    # The bond is a wire between the two points, and it carries the earth rail's name.
    wires = [(w.number, str(w.start), str(w.end), w.point) for w in built.wires]
    assert ("PE", "PE", "PWS1:-", built.point("PE").id) in wires
    assert ("DC_0V", "PWS1:-", "DC_0V", built.point("DC_0V").id) in wires
    # Info never fails a run, even with --strict.
    styled(tmp_path)
    assert main(["check", "--strict", str(path)]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "0 errors, 0 warnings, 1 info."


def test_a_supply_output_whose_only_connection_is_a_bond_is_connected(tmp_path: Path) -> None:
    # Without HMI1 and the supply names, PWS1:- reaches nothing but the bond to PE.
    text = "\n".join(BOND.splitlines()[:6] + BOND.splitlines()[8:10]) + "\n"
    _, built = build_text(tmp_path, text.replace('.pin("-", PE)', '.pin("-", PE).spare("+")'))
    assert [(f.code, f.level) for f in built.findings] == [("earth-bond", "info")]


def test_a_load_pin_between_earth_and_a_rail_shorts_them(tmp_path: Path) -> None:
    # Only a source's own pin is bonded to earth. R1:A1 is a coil pin, so this is a short.
    text = BOND.replace(
        '    HMI1 = HMI("HMI1")',
        '    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")\n    HMI1 = HMI("HMI1")',
    )
    text += "    with power(PE): load(R1)\n    with power(DC_0V): load(R1)\n"
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "two-sources", path, 14)
    assert "DC_0V" in finding.message and "PE" in finding.message


def test_a_rail_is_earth_only_when_declared(tmp_path: Path) -> None:
    text = BOND.replace('PE = Rail.earth("PE")', '(PE,) = Rail.supply("PE")')
    path, built = build_text(tmp_path, text, "panel.py")
    # PE is a supply rail, so pinning the 0 V output to it is no bond, and the
    # earth pins have no earth rail to land on.
    assert codes(built) == [("pin-two-points", 6), ("no-earth-rail", 6), ("no-earth-rail", 8)]
    finding = found(built.findings, "pin-two-points", path, 6)
    assert finding.message == "PWS1:- is already on DC_0V"
    finding = found(built.findings, "no-earth-rail", path, 8)
    assert finding.message == "no earth rail for earth pin HMI1:FG"
    # The file binds PE to the supply rail, so the hint gives the earth rail another name.
    assert 'PE2 = Rail.earth("PE2")' in finding.hint


def test_a_pin_moved_to_earth_that_is_not_a_source_is_on_two_points(tmp_path: Path) -> None:
    # Line 11 feeds HMI1:+ from DC_24V. Pinning it to PE puts it on two points; it is no bond.
    text = BOND.replace("{Return: DC_0V, Earth: PE}", '{Return: DC_0V, Earth: PE, "+": PE}')
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "pin-two-points", path, 8)
    assert finding.message == "HMI1:+ is already on DC_24V"
    assert ("PE", "HMI1:+") not in printed([(w.start, w.end) for w in built.wires])


def test_a_label_that_takes_a_functions_only_pin_connects_it_to_neither(tmp_path: Path) -> None:
    # HMI1's only earth pin is FG. The two .pin()s disagree, so neither stands.
    text = BOND.replace(
        '.pin({Return: DC_0V, Earth: PE}).spare("ETH")',
        '.pin({Return: DC_0V, Earth: PE}) \\\n        .pin("FG", DC_0V).spare("ETH")',
    )
    path, built = build_text(tmp_path, text, "panel.py")
    messages = sorted(
        (f.where.line, f.message, tuple(x.where.line for x in f.frames))
        for f in built.findings
        if f.code == "pin-two-points"
    )
    # One finding for the pin, with a frame for each .pin().
    assert messages == [
        (8, "Two .pin()s put HMI1:FG on PE and on DC_0V, so it is on neither.", (8, 9)),
    ]
    assert "HMI1:FG" not in [str(end) for w in built.wires for end in (w.start, w.end)]
    assert "unconnected-pin" not in [f.code for f in built.findings]


def test_an_earth_pin_on_a_supply_output_is_an_error(tmp_path: Path) -> None:
    text = BOND.replace("{Return: DC_0V, Earth: PE}", "{Return: DC_0V, Earth: DC_0V}")
    path, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [("earth-bond", 6), ("earth-on-supply", 8)]
    finding = found(built.findings, "earth-on-supply", path, 8)
    assert finding.message == "earth pin on DC_0V"
    assert caret_text(finding) == "DC_0V"
    assert finding.hint == "pin it to PE"


def test_an_earth_pin_on_a_line_is_an_error(tmp_path: Path) -> None:
    text = BOND.replace("{Return: DC_0V, Earth: PE}", "{Return: DC_0V, Earth: L1}")
    path, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [("earth-bond", 6), ("earth-on-supply", 8)]
    finding = found(built.findings, "earth-on-supply", path, 8)
    assert finding.message == "earth pin on L1"
    assert caret_text(finding) == "L1"


EARTH_ON_0V = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc"); PE = Rail.earth("PE")
with MAIN:
    PWS1 = PowerSupply("PWS1", phases=3).spare("L1", "L2", "L3", "+").pin(Earth, PE).pin("-", DC_0V)
    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")
    HMI1 = HMI("HMI1").pin({Return: DC_0V, Earth: DC_0V}).spare("ETH")
with Sheet("S", show=[PWS1]):
    with power(DC_24V): load(R1)
    with power(DC_24V): load(HMI1)
"""


# The same mistakes, with every pin named by its label.
EARTH_ON_0V_LABELS = EARTH_ON_0V.replace(
    'ControlRelay("R1").pin(Return, DC_0V)', 'ControlRelay("R1").pin("A2", DC_0V)'
).replace(".pin({Return: DC_0V, Earth: DC_0V})", '.pin("-", DC_0V).pin("FG", DC_0V)')


@pytest.mark.parametrize("text", [EARTH_ON_0V, EARTH_ON_0V_LABELS], ids=["functions", "labels"])
def test_an_earth_pin_on_a_0v_rail_is_an_error(tmp_path: Path, text: str) -> None:
    # Only PE is declared earth. Pinning the supply's 0 V output to the DC_0V rail joins
    # two sources rather than bonding them, and the earth pin on DC_0V is off earth.
    path, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [("two-sources", 6), ("earth-on-supply", 8)]
    assert built.bonds == []
    assert "PWS1:-" in printed(built.point("DC_0V").pins)
    finding = found(built.findings, "earth-on-supply", path, 8)
    assert finding.hint == "pin it to PE"
    # A label key does not say which pin is the earth pin, so the caret label does.
    on = "earth pin on DC_0V" if text == EARTH_ON_0V else "earth pin HMI1:FG on DC_0V"
    assert finding.message == on


def test_a_row_from_the_earth_rail_is_an_error(tmp_path: Path) -> None:
    text = BOND.replace(
        '    HMI1 = HMI("HMI1")',
        '    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")\n    HMI1 = HMI("HMI1")',
    )
    text += "    with power(PE): load(R1)\n"
    path, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [("earth-bond", 6), ("earth-rail-circuit", 13)]
    finding = found(built.findings, "earth-rail-circuit", path, 13)
    assert finding.message == "R1:A1 fed from the earth rail PE"
    assert finding.hint == (
        "take R1:A1 off PE. A ground line takes only terminals, cores, earth pins and shield pins"
    )


def test_a_return_pin_on_the_earth_rail_is_an_error(tmp_path: Path) -> None:
    text = BOND.replace("{Return: DC_0V, Earth: PE}", "{Return: PE, Earth: PE}")
    path, built = build_text(tmp_path, text, "panel.py")
    assert codes(built) == [("earth-bond", 6), ("earth-rail-circuit", 8)]
    finding = found(built.findings, "earth-rail-circuit", path, 8)
    assert finding.message == "HMI1:- on the earth rail PE"
    assert caret_text(finding) == "PE"
    assert "take HMI1:- off PE" in finding.hint


SHIELD = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.device import Device
from ferrule.parts import Load
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac"); PE = Rail.earth("PE")


@dataclass(kw_only=True)
class Sensor(Device):
    power = Load("1", Return("2"), default=True)
    shield = Shield("SH")


with Location("Main"):
    PWS1 = PowerSupply("PWS1", phases=3).pin(Earth, PE).pin("-", PE)
    DC_24V, DC_0V = PWS1.pos("DC_24V"), PWS1.neg("DC_0V")
    S1 = Sensor("S1").pin({Return: DC_0V, Shield: PE})
with Sheet("S"):
    with power(L1, L2, L3): load(PWS1)
    with power(DC_24V): load(S1)
"""


def test_a_shield_pin_lands_on_the_earth_rail(tmp_path: Path) -> None:
    _, built = build_text(tmp_path, SHIELD, "panel.py")
    assert [f.code for f in built.findings] == ["earth-bond"]
    assert "S1:SH" in printed(built.point("PE").pins)


def test_a_label_overrides_a_function_that_reaches_other_pins(tmp_path: Path) -> None:
    # R5-8's coil returns are 1 to 4. Pinning 4 by its label moves only that pin.
    edit = (118, '.pin("1..4", TB2.N, jumpered=True)', '.pin(Return, TB2.N).pin("4", AC_24V_B)')
    path, built = build_text(tmp_path, tumbler(edit))
    assert [f.code for f in built.errors] == []
    assert "R5-8:4" in printed(built.point("24vac-B").pins)
    assert {"R5-8:1", "R5-8:2", "R5-8:3"} <= set(printed(built.point("0vdc").pins))


def test_two_bonds_to_earth_keep_every_name_apart(tmp_path: Path) -> None:
    # Bonding 0vdc and 24vac-B to PE is common practice. Neither joins the other.
    path, built = build_text(
        tmp_path,
        tumbler(
            (98, ".pin(Earth, PE)", '.pin(Earth, PE).pin("-", PE)'),
            (99, "va=50)", 'va=50).pin("24v-3", PE)'),
        ),
    )
    assert built.errors == [] and built.warnings == []
    bonds = [(f.where.line, f.level, f.message) for f in built.findings if f.code == "earth-bond"]
    assert bonds == [
        (98, "info", "0vdc is bonded to PE"),
        (99, "info", "24vac-B is bonded to PE"),
    ]
    wires = printed({(w.start, w.end): w.number for w in built.wires})
    earth = ["PWS1:PE", "PLC1:GRD", "MTR1:E", "MTR2:E", "cbl2:4", "PWS1:-", "T1:24v-3"]
    assert [wires[("PE", pin)] for pin in earth] == ["PE"] * len(earth)
    assert wires[("PWS1:-", "0vdc")] == "0vdc"
    assert wires[("T1:24v-3", "24vac-B")] == "24vac-B"
    assert "PWS1:-" in printed(built.point("0vdc").pins)
    assert "T1:24v-3" in printed(built.point("24vac-B").pins)
    assert not {"PWS1:-", "T1:24v-3"} & set(printed(built.point("PE").pins))


# ── a token written twice on one line (review 1, blocking 1) ────────────


def test_spare_connected_points_at_the_spare_copy(tmp_path: Path) -> None:
    line = '    R1 = ControlRelay("R1").pin("13", DC_24V).pin(Return, DC_0V).spare("13", "14")'
    text = rows(2).replace('    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")', line)
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "spare-connected", path, 6)
    assert finding.where.col == line.index('.spare("13"') + len(".spare(") + 1
    assert caret_text(finding) == '"13"'


def test_spare_connected_by_a_function_points_at_its_key(tmp_path: Path) -> None:
    line = '    R1 = ControlRelay("R1").pin("A2", DC_0V).spare("13", "14", Return)'
    text = rows(2).replace('    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")', line)
    path, built = build_text(tmp_path, text, "panel.py")
    finding = found(built.findings, "spare-connected", path, 6)
    assert caret_text(finding) == "Return"
    assert finding.where.col == line.index("Return") + 1


def test_a_rail_in_a_header_points_at_the_header_copy(tmp_path: Path) -> None:
    line = "    with power(DC_24V), wire(LS2.no, DC_24V): load(R2)"
    path = tmp_path / "panel.py"
    project = ferrule.record(path, source=rows(1) + line + "\n")
    finding = found(project.findings, "point-in-header", path, 16)
    assert finding.where.col == line.rindex("DC_24V") + 1
    assert caret_text(finding) == "DC_24V"


def test_two_tags_on_one_line_keep_two_carets(tmp_path: Path) -> None:
    old = '    R3 = ControlRelay("R3").pin(Return, DC_0V).spare("13", "14")'
    line = '    R3 = ControlRelay("R3").spare("13", "14", "A1", "A2"); R4 = ControlRelay("R3")'
    path = tmp_path / "panel.py"
    project = ferrule.record(path, source=rows(1).replace(old, line))
    finding = found(project.findings, "duplicate-tag", path, 8)
    assert [f.where.col for f in finding.frames] == [
        line.rindex('"R3"') + 1,
        line.index('"R3"') + 1,
    ]
    assert [caret_text(finding, i) for i in (0, 1)] == ['"R3"', '"R3"']


def test_two_findings_about_two_places_on_one_line_are_both_kept(tmp_path: Path) -> None:
    old = '    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")'
    line = (
        '    R1 = ControlRelay("R1").pin(Return, DC_0V, jumpered=True)'
        '.pin(("13", "14"), DC_0V, jumpered=True)'
    )
    path, built = build_text(tmp_path, rows(1).replace(old, line), "panel.py")
    spans = [f for f in built.findings if f.code == "jumper-span"]
    assert [f.where.line for f in spans] == [6, 6]
    assert sorted(f.where.col for f in spans) == [
        line.index("jumpered=") + 1,
        line.rindex("jumpered=") + 1,
    ]
    assert all(caret_text(f) == "jumpered=True" for f in spans)


def test_a_token_on_a_later_line_of_a_call_moves_the_frame_there(tmp_path: Path) -> None:
    edit = (126, '"speed.in": "WHT/BRN"', '"speed.ix": "WHT/BRN"')
    finding = refused(ferrule.record(tmp_path / "tumbler.py", source=tumbler(edit)))
    assert (finding.code, finding.where.line) == ("unknown-pin", 126)
    assert caret_text(finding) == '"speed.ix"'


def test_a_call_that_runs_onto_the_next_line_ends_before_its_comment() -> None:
    line = '    MTR2 = Motor("MTR2", "BlowerMotor", speed_switch="NO",   # closed at speed'
    assert code_end(line) == line.index("   #")
    assert code_end('    x = f(  # "a" (') == len("    x = f(")


def test_check_prints_a_line_whose_characters_the_pipe_can_not_encode(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    text = rows(1).replace('.spare("13", "14")', '.spare("9")  # 10 Ω coil → PLC', 1)
    path.write_text(text, encoding="utf-8")
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    run = subprocess.run(
        [sys.executable, "-m", "ferrule", "check", str(path)],
        capture_output=True,
        env=env,
        check=False,
    )
    assert run.returncode == 1, run.stderr
    assert b"Traceback" not in run.stderr
    assert b"10 \\u03a9 coil \\u2192 PLC" in run.stdout


def test_two_pins_on_one_line_without_columns_keep_both_points(tmp_path: Path) -> None:
    # Without columns, the two .pin()s on line 8 share one place, file:8.
    text = BOND.replace(
        '.pin({Return: DC_0V, Earth: PE}).spare("ETH")',
        '.pin({Return: DC_0V, Earth: PE}).pin("FG", DC_0V).spare("ETH")',
    )
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    script = (
        "import sys, ferrule\n"
        "built = ferrule.build(ferrule.record(sys.argv[1]))\n"
        "for f in built.findings:\n"
        "    if f.code == 'pin-two-points':\n"
        "        print(f.where.line, len(f.frames), f.message)\n"
    )
    out = subprocess.run(
        [sys.executable, "-X", "no_debug_ranges", "-c", script, str(path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert out == ["8 1 Two .pin()s put HMI1:FG on DC_0V and on PE, so it is on neither."]
