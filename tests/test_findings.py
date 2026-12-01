"""Each grammar mistake in a drawing file becomes a finding with file:line and a hint.

Most cases change one line of the Tumbler answer key. The line number and the
old text are both checked, so a change to tumbler.py fails here loudly
instead of testing the wrong line.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from test_build import caret_text

import ferrule
from ferrule import Finding

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"


def edit(line: int, old: str, new: str) -> str:
    """Return Tumbler's text with *old* replaced by *new* on *line* (1-based)."""
    lines = TUMBLER.read_text(encoding="utf-8").splitlines(keepends=True)
    assert old in lines[line - 1], f"tumbler.py:{line} no longer holds {old!r}"
    lines[line - 1] = lines[line - 1].replace(old, new, 1)
    return "".join(lines)


def found(findings: list[Finding], code: str, file: Path, line: int) -> Finding:
    hits = [f for f in findings if f.code == code and f.where.line == line]
    assert hits, f"no {code} at line {line}: {[str(f) for f in findings]}"
    assert Path(hits[0].where.file) == file.resolve()
    assert hits[0].hint, f"{code} at line {line} has no hint"
    return hits[0]


# (code, line the finding is at, line edited, old text, new text, words of the hint)
TUMBLER_EDITS = [
    ("row-outside-sheet", 87, 86, 'with Sheet("AC Power"):', "if True:", "with Sheet("),
    ("row-in-location", 51, 51, 'TB4  = Strip("TB4")', "with power(L1): load(CB1)", "close"),
    ("sheet-nested", 100, 100, "...", 'with Sheet("Inner"): ...', "close the enclosing block"),
    ("endpoint-outside-row", 100, 100, "...", "sense(PLC1.x[7])", "with power(DC_24V)"),
    ("power-empty", 130, 130, "power(DC_24V)", "power()", "power(DC_24V)"),
    ("wire-empty", 141, 141, 'wire(R3.valve("8"))', "wire()", "wire(LS1)"),
    ("empty-power", 131, 131, "load(AS1)", "...", "remove the block"),
    ("open-wire", 141, 141, "load(SV1)", "...", "as NAME"),
    ("unused-point", 127, 131, "power(HORN)", "power(DC_24V)", "power(HORN)"),
    ("comment-twice", 100, 100, "...", 'comment("a"); comment("b")', "keep one"),
    ("comment-dangling", 100, 100, "...", 'comment("a")', "directly above"),
    ("not-through", 141, 141, 'R3.valve("8")', "R3.call", "load(R3.call)"),
    ("wrong-verb", 141, 141, "load(SV1)", "load(R3.valve)", "wire(R3.valve)"),
    ("wrong-verb", 105, 105, "sense(PLC1.x[1])", "sense(R4.coil)", "load(R4.coil)"),
    ("not-source", 130, 130, "power(DC_24V)", "power(HMI1.power)", "load(HMI1.power)"),
    ("no-default", 141, 141, 'R3.valve("8")', 'R3("8")', "R3.valve"),
    ("no-nc", 135, 135, 'LS3("24")', '~LS3("24")', "write LS3"),
    ("no-nc", 112, 112, 'PLC1.y[1]("9")', '~PLC1.y[1]("9")', "remove the ~"),
    ("no-nc", 141, 141, "load(SV1)", "load(~SV1)", "load(SV1)"),
    ("no-no", 137, 137, '~TS1("26")', 'TS1("26")', "~TS1"),
    (
        "point-in-header",
        135,
        135,
        'wire(LS3("24"))',
        'wire(CALL_HEAT, LS3("24"))',
        "power(CALL_HEAT)",
    ),
    ("bad-item", 141, 141, "load(SV1)", 'load("SV1")', "load(C1.coil)"),
    ("label-empty", 88, 88, 'OL1("L4,L5,L6")', 'OL1("L4,,L6")', "separated by commas"),
    ("duplicate-tag", 74, 74, 'Horn("AS1")', 'Horn("HMI1")', "its own tag"),
    ("duplicate-tag", 51, 51, 'Strip("TB4")', 'Strip("TB3")', "its own tag"),
    ("duplicate-tag", 81, 81, 'Cable("cbl2"', 'Cable("cbl1"', "its own tag"),
    ("duplicate-tag", 22, 22, 'Rail("PE", earth=True)', 'Rail("L1")', "declare each rail once"),
    ("unused-earth", 54, 54, ".pin(Earth, PE)", '.unused("E")', "MTR1.pin(Earth, PE)"),
    ("pin-target", 46, 46, ".pin(Return, AC_24V_B)", '.pin(Return, "24vac-B")', "as NAME"),
    ("pin-what", 46, 46, ".pin(Return, AC_24V_B)", ".pin(None, AC_24V_B)", '"1..4"'),
    (
        "cable-in-location",
        51,
        51,
        'TB4  = Strip("TB4")',
        'TB4 = Cable("cbl9", ends=(MAIN, MACH))',
        "after the Location blocks",
    ),
    ("cable-ends", 81, 81, "ends=(MAIN, HMIP)", "ends=(MAIN,)", "ends=(MAIN, MACH)"),
    ("show-item", 99, 99, "show=[TB1, TB2, TB3]", "show=[TB1, PLC1]", "strips and cables"),
    ("fitted-item", 34, 34, "fitted=[OL1]", 'fitted=["OL1"]', "fitted=[OL1]"),
    ("fitted-twice", 35, 35, "fitted=[OL2]", "fitted=[OL1]", "one fitted= only"),
    ("duplicate-tag", 17, 17, 'Location("HMIPanel")', 'Location("MainPanel")', "declare each"),
    ("pin-extra", 73, 73, "PE})", "PE}, DC_24V)", "put it in the dict"),
    ("power-as", 103, 103, "power(DC_24V):", "power(DC_24V) as FEED:", "with wire(...) as FEED"),
    ("as-target", 94, 94, "as (L10, L11, L12)", "as (L10, (L11, L12))", "as (A, B, C)"),
    ("not-a-block", 141, 141, 'with wire(R3.valve("8")):', 'wire(R3.valve("8"));', "with wire("),
    ("not-a-block", 131, 131, "with power(HORN):", "power(HORN);", "with power("),
    ("not-a-block", 143, 143, 'with Sheet("Cables"', 'if Sheet("Cables"', "with Sheet("),
    ("nc-point", 131, 131, "power(HORN)", "power(~HORN)", "remove the ~ and write HORN"),
    ("nc-point", 87, 87, "power(L1, L2, L3)", "power(~L1, L2, L3)", "write L1"),
    ("label-point", 87, 87, "power(L1, L2, L3)", 'power(L1("X"), L2, L3)', 'LS1("1")'),
    ("endpoint-count", 130, 130, "load(HMI1)", "load(HMI1, AS1)", "one load() for each"),
]


@pytest.mark.parametrize(
    ("code", "at", "line", "old", "new", "hint"),
    TUMBLER_EDITS,
    ids=[f"{case[0]}-{case[2]}" for case in TUMBLER_EDITS],
)
def test_tumbler_edit(code: str, at: int, line: int, old: str, new: str, hint: str) -> None:
    project = ferrule.record(TUMBLER, source=edit(line, old, new))
    finding = found(project.findings, code, TUMBLER, at)
    assert finding.level == "error"
    assert hint in finding.hint
    assert finding.concise().startswith(f"tumbler.py:{at}:")
    assert f": error[{code}]: " in finding.concise()
    assert str(finding).startswith(f"[{code}] error\n")
    assert f"\n --> tumbler.py:{at}:" in str(finding)


# ── short files ────────────────────────────────────────────────────────

HEAD = """\
from ferrule import *
MAIN = Location("Main")
DC_24V = Rail("DC_24V")
with MAIN:
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1")
    R2 = ControlRelay("R2")
"""


def record_text(tmp_path: Path, body: str) -> tuple[Path, ferrule.RecordedProject]:
    path = tmp_path / "panel.py"
    path.write_text(HEAD + body, encoding="utf-8")
    return path, ferrule.record(path)


def line_of(path: Path, marker: str) -> int:
    lines = path.read_text(encoding="utf-8").splitlines()
    return next(i for i, text in enumerate(lines, 1) if marker in text)


def test_as_target_not_a_name(tmp_path: Path) -> None:
    path, project = record_text(
        tmp_path,
        """\
class Box:
    pass
box = Box()
with Sheet("S"):
    with power(DC_24V):
        with wire(LS1) as box.end:  # here
            load(R1)
""",
    )
    finding = found(project.findings, "as-target", path, line_of(path, "# here"))
    assert "as NAME" in finding.hint


def test_point_inside_and_outside_or(tmp_path: Path) -> None:
    path, project = record_text(
        tmp_path,
        """\
with Sheet("S"):
    with power(DC_24V):
        with wire(LS1) as FEED: ...
    with power(DC_24V):
        with wire(Or(FEED, LS2)):  # first branch
            load(R1)
        with wire(Or(LS2, And(FEED, R2))):  # And branch
            load(R1)
        with wire(LS2, And(FEED, R2.contact)):  # here
            load(R2)
""",
    )
    finding = found(project.findings, "point-in-header", path, line_of(path, "# here"))
    assert "Or branch" in finding.hint
    assert {f.code for f in project.findings} == {"point-in-header"}


def test_unused_point_in_a_tuple(tmp_path: Path) -> None:
    path, project = record_text(
        tmp_path,
        """\
with Sheet("S"):
    with power(DC_24V, DC_24V):
        with wire(LS1) as (A, B): ...  # here
""",
    )
    finding = found(project.findings, "unused-point", path, line_of(path, "# here"))
    assert "power(A, B)" in finding.hint


def test_point_used_by_pin_counts(tmp_path: Path) -> None:
    _, project = record_text(
        tmp_path,
        """\
with Sheet("S"):
    with power(DC_24V):
        with wire(LS1) as FED: ...
R2.pin("A1", FED)
""",
    )
    assert project.findings == []


def test_comment_at_end_of_file(tmp_path: Path) -> None:
    path, project = record_text(tmp_path, 'comment("last words")  # here\n')
    finding = found(project.findings, "comment-dangling", path, line_of(path, "# here"))
    assert "directly above" in finding.hint


def test_comment_attaches_to_next_row(tmp_path: Path) -> None:
    _, project = record_text(
        tmp_path,
        """\
with Sheet("S"):
    comment("Door")
    with power(DC_24V):
        comment("closed when shut")
        with wire(LS1):
            load(R1)
""",
    )
    assert project.findings == []
    block = project.sheets[0].body[0]
    assert block.comment == "Door"
    assert block.body[0].comment == "closed when shut"


def test_findings_name_the_file_they_are_in(tmp_path: Path) -> None:
    (tmp_path / "sheets.py").write_text(
        'from panel_head import *\nwith Sheet("S"):\n    with power():\n        load(R1)\n',
        encoding="utf-8",
    )
    (tmp_path / "panel_head.py").write_text(HEAD, encoding="utf-8")
    main = tmp_path / "main.py"
    main.write_text("from sheets import *\n", encoding="utf-8")
    project = ferrule.record(main)
    found(project.findings, "power-empty", tmp_path / "sheets.py", 3)


def test_wire_whose_source_cant_be_read(tmp_path: Path) -> None:
    _, project = record_text(
        tmp_path,
        r"""
GENERATED = "with power(DC_24V):\n    with wire(LS1) as END:\n        load(R1)\n"
with Sheet("S"):
    exec(compile(GENERATED, "<generated>", "exec"))
""",
    )
    [finding] = project.findings
    assert (finding.code, finding.level) == ("no-source", "warning")
    assert finding.where.file == "<generated>" and finding.where.line == 2
    assert "ferrule.record(path)" in finding.hint


def test_point_used_outside_a_sheet_is_not_unused(tmp_path: Path) -> None:
    path, project = record_text(
        tmp_path,
        """\
with Sheet("S"):
    with power(DC_24V):
        with wire(LS1) as FED: ...
with power(FED):  # here
    load(R1)
""",
    )
    assert [(f.code, f.where.line) for f in project.findings] == [
        ("row-outside-sheet", line_of(path, "# here"))
    ]


def test_a_row_names_a_kept_reference_at_its_own_line() -> None:
    project = ferrule.record(TUMBLER, source=edit(130, "load(HMI1)", "load(DC_24V)"))
    finding = found(project.findings, "wrong-verb", TUMBLER, 130)
    assert finding.message == "a Source part, and load() takes only a Load or a Transform"
    assert caret_text(finding) == "DC_24V"
    assert "power(DC_24V)" in finding.hint


def test_an_indirect_call_does_not_borrow_the_outer_call_text(tmp_path: Path) -> None:
    path, project = record_text(
        tmp_path,
        """\
with Sheet("S"):
    with power(DC_24V):
        list(map(load, [LS2]))  # here
""",
    )
    finding = found(project.findings, "wrong-verb", path, line_of(path, "# here"))
    assert "map(" not in finding.hint


def test_each_element_of_a_multi_line_header_has_its_line(tmp_path: Path) -> None:
    path, project = record_text(
        tmp_path,
        """\
with MAIN:
    R9 = IgnitionControl("R9")
with Sheet("S"):
    with power(DC_24V):
        with wire(
            LS1,
            R9,  # here
        ):
            load(R2)
""",
    )
    found(project.findings, "no-default", path, line_of(path, "# here"))


def test_tuple_target_with_a_star_still_unpacks(tmp_path: Path) -> None:
    path, project = record_text(
        tmp_path,
        """\
with Sheet("S"):
    with power(DC_24V, DC_24V, DC_24V):
        with wire(LS1) as (A, *rest):  # here
            load(R1)
""",
    )
    found(project.findings, "as-target", path, line_of(path, "# here"))
    assert [p.name for p in project.points] == [None, None]


def test_a_rail_can_start_an_or_branch(tmp_path: Path) -> None:
    _, project = record_text(
        tmp_path,
        """\
with Sheet("S"):
    with power(DC_24V):
        with wire(LS1) as FED: ...
        with wire(Or(DC_24V, LS2), And(R1.contact)):
            load(R2)
    with power(FED):
        load(R1)
""",
    )
    assert project.findings == []


def test_a_lone_pin_names_itself_in_pin(tmp_path: Path) -> None:
    _, project = record_text(
        tmp_path,
        """\
with MAIN:
    PX = Prox3W("PX")
    PX.pin(PX.ret, DC_24V)
""",
    )
    assert project.findings == []
    assert project.pin_decls[0].pins == ("BU",)


def test_a_rail_given_to_load_is_one_finding(tmp_path: Path) -> None:
    path, project = record_text(
        tmp_path,
        """\
with Sheet("S"):
    with power(DC_24V):
        load(DC_24V)  # here
""",
    )
    assert [(f.code, f.where.line) for f in project.findings] == [
        ("bad-item", line_of(path, "# here"))
    ]


def test_a_file_with_a_byte_order_mark_records(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(HEAD, encoding="utf-8-sig")
    assert [d.tag for d in ferrule.record(path).devices] == ["LS1", "LS2", "R1", "R2"]


def test_a_changed_sheet_file_is_read_again(tmp_path: Path) -> None:
    (tmp_path / "head.py").write_text(HEAD, encoding="utf-8")
    sheet = tmp_path / "sheet.py"
    main = tmp_path / "main.py"
    main.write_text("from sheet import *\n", encoding="utf-8")
    body = 'from head import *\nwith Sheet("S"):\n    with power(DC_24V):\n        with wire(LS1) as {0}: ...\n    with power({0}): load(R1)\n'
    sheet.write_text(body.format("A"), encoding="utf-8")
    assert [p.name for p in ferrule.record(main).points] == ["A"]
    sheet.write_text(body.format("DOOR"), encoding="utf-8")
    second = ferrule.record(main)
    assert [p.name for p in second.points] == ["DOOR"]
    assert second.findings == []


def test_as_names_without_column_positions() -> None:
    # `-X no_debug_ranges` drops columns from positions, and the lookup matches on lines.
    script = (
        "import ferrule\n"
        f"p = ferrule.record({str(TUMBLER)!r})\n"
        "print([p.name for p in p.points], [str(f) for f in p.findings])\n"
    )
    out = subprocess.run(
        [sys.executable, "-X", "no_debug_ranges", "-c", script],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert out == "['L10', 'L11', 'L12', 'CALL_HEAT', 'HORN'] []"
