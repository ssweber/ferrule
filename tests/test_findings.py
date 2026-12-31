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
from refused import refused
from test_build import caret_text

import ferrule
from ferrule.findings import Finding
from ferrule.parts import Load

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
    ("row-outside-sheet", 153, 152, 'with Sheet("AC Power"):', "if True:", "with Sheet("),
    (
        "row-in-location",
        122,
        121,
        'KPR_SCE_24("R4", "SailRelay")',
        'KPR_SCE_24("R4", "SailRelay")\n    with power(L1): load(CB1)',
        "close",
    ),
    ("sheet-nested", 222, 222, "...", 'with Sheet("Inner"): ...', "close the enclosing block"),
    ("endpoint-outside-row", 222, 222, "...", "sense(PLC1.x[7])", "with power(...): sense(...)"),
    ("power-empty", 200, 200, "power(TB2.P, ", "power(", "power(DC_24V)"),
    ("wire-empty", 173, 173, 'wire(LS1("1"), cbl1[3])', "wire()", "wire(PB1)"),
    ("empty-power", 217, 217, "load(SV1)", "...", "remove the block"),
    ("open-wire", 192, 192, "load(C1)", "...", "as NAME"),
    ("unused-point", 197, 202, "power(HORN,", "power(TB2.P,", "power(HORN)"),
    ("comment-twice", 222, 222, "...", 'comment("a"); comment("b")', "keep one"),
    ("comment-dangling", 222, 222, "...", 'comment("a")', "directly above"),
    ("not-through", 175, 175, 'R4.contact.no("3")', "R4.coil", "load(R4.coil)"),
    (
        "not-through",
        217,
        217,
        'power(R3.valve("8"), ret=R3["A2"])',
        'power(TB3.A, ret=R3["A2"]), wire(R3.valve("8"))',
        'power(R3.valve("8"))',
    ),
    ("wrong-verb", 192, 192, "load(C1)", "load(R4.contact)", "wire(R4.contact.no)"),
    ("wrong-verb", 217, 217, "load(SV1)", "load(R3.valve)", "power(R3.valve)"),
    ("wrong-verb", 173, 173, "sense(PLC1.x[1])", "sense(R4.coil)", "load(R4.coil)"),
    ("wrong-verb", 173, 173, "sense(PLC1.x[1])", "feed(PLC1.x[1])", "sense(PLC1.x[1])"),
    ("wrong-verb", 192, 192, "load(C1)", "feed(R4.coil)", "load(R4.coil)"),
    ("wrong-verb", 192, 192, "load(C1)", "feed(R3.valve)", "power(R3.valve)"),
    ("no-default", 192, 192, "load(C1)", "feed(C1)", "C1.poles"),
    ("not-source", 200, 200, "power(TB2.P,", "power(HMI1.power,", "load(HMI1.power)"),
    ("no-default", 212, 212, 'MTR2.speed("25")', 'MTR2("25")', "MTR2.speed"),
    ("no-nc", 210, 210, 'LS3("24")', 'LS3.nc("24")', "write LS3"),
    ("no-nc", 182, 182, 'PLC1.y[1]("9")', 'PLC1.y[1].nc("9")', "remove .nc"),
    ("no-nc", 217, 217, "load(SV1)", "load(SV1.nc)", "load(SV1)"),
    ("no-no", 212, 212, 'TS1.nc("26")', 'TS1("26")', "TS1.nc"),
    (
        "point-in-header",
        210,
        210,
        'wire(TB4[1], LS3("24"), TB4[2])',
        'wire(CALL_HEAT, LS3("24"))',
        "power(CALL_HEAT)",
    ),
    ("bad-item", 217, 217, "load(SV1)", 'load("SV1")', "load(C1.coil)"),
    ("label-empty", 156, 156, 'OL1("L4,L5,L6")', 'OL1("L4,,L6")', "separated by commas"),
    ("label-empty", 156, 156, 'OL1("L4,L5,L6")', "OL1()", "separated by commas"),
    ("label-args", 156, 156, 'OL1("L4,L5,L6")', 'OL1("L4", "L5", "L6")', 'write "L4,L5,L6"'),
    ("label-args", 182, 182, 'PLC1.y[1]("9")', 'PLC1.y[1]("9", 10)', 'write "9,10"'),
    ("duplicate-tag", 145, 145, 'Horn("AS1")', 'Horn("HMI1")', "its own tag"),
    ("duplicate-tag", 95, 95, 'Strip("TB4",', 'Strip("TB3",', "its own tag"),
    ("duplicate-tag", 88, 88, 'Cable("cbl2"', 'Cable("cbl1"', "its own tag"),
    ("duplicate-tag", 84, 84, 'Rail.earth("PE")', 'Rail.earth("L1")', "declare each rail once"),
    ("spare-earth", 124, 124, ".pin(Earth, PE)", '.spare("E")', "MTR1.pin(Earth, PE)"),
    ("pin-target", 135, 135, ".pin(Return, TB2.N)", '.pin(Return, "0vdc")', "as NAME"),
    ("pin-what", 135, 135, ".pin(Return, TB2.N)", ".pin(None, TB2.N)", '"1..4"'),
    (
        "cable-in-location",
        95,
        95,
        "T=Terminals(4, wires=4))",
        'T=Terminals(4, wires=4)); Cable("cbl9", ends=(MAIN, MACH))',
        "after the Location blocks",
    ),
    ("cable-ends", 88, 88, "ends=(MAIN, HMIP)", "ends=(MAIN,)", "ends=(MAIN, MACH)"),
    (
        "show-item",
        167,
        167,
        "show=[TB1, TB2, TB3]",
        "show=[TB1, OL1.trip]",
        "list only strips, cables, devices and picture files in show=",
    ),
    ("mount-item", 105, 105, ".mount(OL1,", '.mount("OL1",', "mount declared devices only"),
    ("bus-host", 116, 116, ", cpu=PLC1", "", "write cpu="),
    ("bus-host", 116, 116, "cpu=PLC1", 'cpu="PLC1"', "name the device that AI2 plugs into in cpu="),
    ("bus-host", 116, 116, "cpu=PLC1", "cpu=C2", "name the device that AI2 plugs into in cpu="),
    ("duplicate-tag", 79, 79, 'Location("HMIPanel")', 'Location("MainPanel")', "declare each"),
    ("pin-extra", 113, 113, "PE})", "PE}, DC_24V)", "put it in the dict"),
    ("power-as", 171, 171, "power(TB2.P):", "power(TB2.P) as FEED:", "with wire(...) as FEED"),
    ("as-target", 160, 160, "as (L10, L11, L12)", "as (L10, (L11, L12))", "as (A, B, C)"),
    (
        "not-a-block",
        173,
        173,
        'with wire(LS1("1"), cbl1[3]):',
        'wire(LS1("1"), cbl1[3]);',
        "with wire(",
    ),
    (
        "not-a-block",
        217,
        217,
        'with power(R3.valve("8"), ret=R3["A2"]):',
        'power(R3.valve("8"), ret=R3["A2"]);',
        "with power(",
    ),
    ("not-a-block", 221, 221, 'with Sheet("Cables"', 'if Sheet("Cables"', "with Sheet("),
    ("nc-point", 202, 202, "power(HORN,", "power(~HORN,", "remove the ~ and write HORN"),
    ("nc-point", 153, 153, "power(L1, L2, L3)", "power(~L1, L2, L3)", "write L1"),
    ("label-point", 153, 153, "power(L1, L2, L3)", 'power(L1("X"), L2, L3)', 'PB1("1")'),
    ("label-point", 153, 153, "power(L1, L2, L3)", 'power(L1("X", "Y"), L2, L3)', 'PB1("1")'),
    ("label-point", 210, 210, "TB4[1], LS3", 'TB4[1]("5", "6"), LS3', "write TB4[1]"),
    ("endpoint-count", 201, 201, "load(HMI1)", "load(HMI1, AS1)", "one load() for each"),
]


# These findings change no wire. A build with only these still writes the lock.
WARNINGS = {"comment-twice", "comment-dangling", "empty-power"}


@pytest.mark.parametrize(
    ("code", "at", "line", "old", "new", "hint"),
    TUMBLER_EDITS,
    ids=[f"{case[0]}-{case[2]}" for case in TUMBLER_EDITS],
)
def test_tumbler_edit(code: str, at: int, line: int, old: str, new: str, hint: str) -> None:
    project = ferrule.record(TUMBLER, source=edit(line, old, new))
    finding = found(project.findings, code, TUMBLER, at)
    level = "warning" if code in WARNINGS else "error"
    assert finding.level == level
    assert hint in finding.hint
    assert finding.concise().startswith(f"tumbler.py:{at}:")
    assert f": {level}[{code}]: " in finding.concise()
    assert str(finding).startswith(f"[{code}] {level}\n")
    assert f"\n --> tumbler.py:{at}:" in str(finding)


def test_tumbler_overload_mounted_on_two_contactors() -> None:
    # The build counts the hosts of OL1, so the finding comes from the build.
    project = ferrule.record(TUMBLER, source=edit(106, ".mount(OL2,", ".mount(OL1,"))
    finding = found(ferrule.build(project).findings, "mount-twice", TUMBLER, 106)
    assert finding.level == "error"
    assert finding.message == "OL1 is mounted on C1 and C2, and it has one plug."
    assert finding.hint == "mount OL1 once, on one device"
    assert [frame.where.line for frame in finding.frames] == [106, 105]


@pytest.mark.parametrize(
    ("line", "old", "new", "caret", "hint"),
    [
        (
            156,
            'OL1("L4,L5,L6")',
            'OL1("L4", "L5", "L6")',
            'OL1("L4", "L5", "L6")',
            'write "L4,L5,L6"',
        ),
        (
            160,
            '"L10,L11,L12"',
            '"L10", "L11", "L12"',
            'CB1("L10", "L11", "L12")',
            'write "L10,L11,L12"',
        ),
        # A blank argument is left out of the hint and of the numbers.
        (173, 'LS1("1")', 'LS1("1", "")', 'LS1("1", "")', 'write "1"'),
    ],
)
def test_separate_wire_numbers_leave_one_finding(
    line: int, old: str, new: str, caret: str, hint: str
) -> None:
    # The record goes on, and the build adds nothing to the one finding.
    built = ferrule.build(ferrule.record(TUMBLER, source=edit(line, old, new)))
    mistakes = [f for f in built.findings if f.level != "info"]
    assert [(f.code, f.where.line) for f in mistakes] == [("label-args", line)]
    assert caret_text(mistakes[0]) == caret
    assert mistakes[0].hint == hint


def test_separate_wire_numbers_leave_a_value_that_is_not_text_out_of_the_hint() -> None:
    built = ferrule.build(ferrule.record(TUMBLER, source=edit(173, 'LS1("1")', 'LS1("1", 2.5)')))
    mistakes = [f for f in built.findings if f.level != "info"]
    assert sorted((f.code, f.where.line, f.hint) for f in mistakes) == [
        ("label-args", 173, 'write "1"'),
        ("text-value", 173, 'write the wire number in quotes, such as C1("17")'),
    ]


def test_separate_wire_numbers_with_no_text_get_an_example_hint() -> None:
    built = ferrule.build(ferrule.record(TUMBLER, source=edit(173, 'LS1("1")', "LS1(1.5, 2.5)")))
    finding = found(built.findings, "label-args", TUMBLER, 173)
    assert finding.hint == 'write the wire numbers in one string, such as "90,91"'


def test_separate_wire_numbers_label_the_wires_as_one_string() -> None:
    built = ferrule.build(
        ferrule.record(TUMBLER, source=edit(156, '"L4,L5,L6"', '"L4", "L5", "L6"'))
    )
    finding = found(built.findings, "label-args", TUMBLER, 156)
    assert finding.message == "wire numbers in 3 arguments"
    assert finding.hint == 'write "L4,L5,L6"'
    numbered = {w.number for w in built.wires if "OL1:" in f"{w.start} {w.end}"}
    assert {"L4", "L5", "L6"} <= numbered


# ── short files ────────────────────────────────────────────────────────

HEAD = """\
from ferrule import *
from ferrule.device import Device, Each
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Input, Load, Pin, Port, Source, Through, Transform
MAIN = Location("Main")
(DC_24V,) = Rail.supply("DC_24V")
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
        with wire(LS1.no) as box.end:  # here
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
        with wire(LS1.no) as FEED: ...
    with power(DC_24V):
        with wire(Or(FEED, LS2.no)):  # first branch
            load(R1)
        with wire(Or(LS2.no, And(FEED, R2))):  # And branch
            load(R1)
        with wire(LS2.no, And(FEED, R2.contact)):  # here
            load(R2)
""",
    )
    finding = found(project.findings, "point-in-header", path, line_of(path, "# here"))
    assert "Or branch" in finding.hint
    assert {f.code for f in project.findings} == {"point-in-header"}


@pytest.mark.parametrize(
    "group",
    [
        "Or(NEXT, And(DC_24V, R2.contact))",
        "And(Or(NEXT, DC_24V), R2.contact)",
        "Or(Or(NEXT, DC_24V))",
    ],
)
def test_a_point_before_an_or_of_points_leads_nowhere(tmp_path: Path, group: str) -> None:
    path, project = record_text(
        tmp_path,
        f"""\
with Sheet("S"):
    with power(DC_24V):
        with wire(LS1.no) as FEED: load(R1)
    with power(DC_24V):
        with wire(LS2.no) as NEXT: load(R2)
    with power(DC_24V):
        with wire(Or(R1.contact, And(FEED, Or(NEXT, R2.contact)))):  # a device in a branch
            load(R1)
        with wire(Or(R1.contact, And(FEED, {group}))):  # here
            load(R1)
""",
    )
    finding = found(project.findings, "point-in-header", path, line_of(path, "# here"))
    assert "FEED leads nowhere" in finding.frames[0].label
    assert "remove FEED" in finding.hint
    assert len(project.findings) == 1


def test_unused_point_in_a_tuple(tmp_path: Path) -> None:
    path, project = record_text(
        tmp_path,
        """\
with Sheet("S"):
    with power(DC_24V, DC_24V):
        with wire(LS1.no) as (A, B): ...  # here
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
        with wire(LS1.no) as FED: ...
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
        with wire(LS1.no):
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
GENERATED = "with power(DC_24V):\n    with wire(LS1.no) as END:\n        load(R1)\n"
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
        with wire(LS1.no) as FED: ...
with power(FED):  # here
    load(R1)
""",
    )
    assert [(f.code, f.where.line) for f in project.findings] == [
        ("row-outside-sheet", line_of(path, "# here"))
    ]


def test_a_row_names_a_kept_reference_at_its_own_line() -> None:
    project = ferrule.record(TUMBLER, source=edit(201, "load(HMI1)", "load(DC_24V)"))
    finding = found(project.findings, "wrong-verb", TUMBLER, 201)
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
    R9 = RelayModule("R9")
with Sheet("S"):
    with power(DC_24V):
        with wire(
            LS1.no,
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
        with wire(LS1.no) as (A, *rest):  # here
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
        with wire(LS1.no) as FED: ...
        with wire(Or(DC_24V, LS2.no), And(R1.contact)):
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
    HMI1 = HMI("HMI1")
    HMI1.pin(HMI1.earth, DC_24V)
""",
    )
    assert project.findings == []
    assert project.pin_decls[0].pins == ("FG",)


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


PART_TYPES = [
    ("Load(R1)", "in a row, write load(R1)"),
    ("Transform(R1)", "in a row, write load(R1)"),
    ("Input(R1.coil)", "in a row, write sense(R1.coil)"),
    ("Source(R1)", "in a row, write power(R1)"),
    ("Through(LS1)", "in a row, write wire(LS1)"),
    ('Through(("1L1", R1))', "in a row, write wire(R1)"),
    ("Pin(R1)", "in a row, write wire(R1), load(R1) or sense(R1), by what R1 does"),
    ("Port(R1)", 'join its port to another with a Cable: Cable("eth1", ends=(R1, ...))'),
]


@pytest.mark.parametrize(("call", "hint"), PART_TYPES, ids=[c for c, _ in PART_TYPES])
def test_a_part_type_written_in_a_row_is_a_finding(tmp_path: Path, call: str, hint: str) -> None:
    # HEAD imports the part types, as a file that writes its own types does, so a row can call
    # Load where it means load.
    path, project = record_text(
        tmp_path,
        f"""\
with Sheet("S"):
    with power(DC_24V):
        with wire(LS1.no):
            {call}  # here
    with power(DC_24V):
        load(R2)
""",
    )
    finding = found(project.findings, "part-type", path, line_of(path, "# here"))
    assert [f.code for f in project.findings] == ["part-type"]
    assert caret_text(finding) == call
    assert finding.hint == hint


def test_a_pin_function_written_in_a_row_is_named_as_written(tmp_path: Path) -> None:
    path, project = record_text(
        tmp_path,
        """with Sheet("S"):
    with power(DC_24V):
        with wire(LS1.no):
            Return(R1)  # here
""",
    )
    finding = found(project.findings, "part-type", path, line_of(path, "# here"))
    assert finding.frames[0].label.startswith("Return declares")


def test_a_part_type_in_a_device_type_asks_for_pin_names(tmp_path: Path) -> None:
    path, project = record_text(
        tmp_path,
        """class Lamp(Device):
    lamp = Load(1, Return("2"))  # here
""",
    )
    finding = found(project.findings, "part-type", path, line_of(path, "# here"))
    assert finding.hint == 'give pin names as strings, such as Load("A1")'


def test_a_part_type_called_on_a_device_outside_a_recording_raises() -> None:
    with pytest.raises(TypeError, match=r"Load\(\) accepts pin names"):
        Load(object())  # ty: ignore[invalid-argument-type]


def test_a_file_with_a_byte_order_mark_records(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(HEAD, encoding="utf-8-sig")
    assert [d.tag for d in ferrule.record(path).devices] == ["LS1", "LS2", "R1", "R2"]


def test_a_changed_sheet_file_is_read_again(tmp_path: Path) -> None:
    (tmp_path / "head.py").write_text(HEAD, encoding="utf-8")
    sheet = tmp_path / "sheet.py"
    main = tmp_path / "main.py"
    main.write_text("from sheet import *\n", encoding="utf-8")
    body = 'from head import *\nwith Sheet("S"):\n    with power(DC_24V):\n        with wire(LS1.no) as {0}: ...\n    with power({0}): load(R1)\n'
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


def test_stray_comments_do_not_stop_the_build() -> None:
    source = edit(222, "...", 'comment("a"); comment("b")')
    built = ferrule.build(ferrule.record(TUMBLER, source=source))
    assert built.errors == []
    assert {"comment-twice", "comment-dangling"} <= {f.code for f in built.findings}


# ── a family whose indexes are not whole numbers ─────────────────────────

CARD = """\
class Card(Device):
    o = Each()

    def define(self):
        parts = super().define()
        for i in (1, 2):
            parts[f"o[{i}, 1]"] = Contact(no=(f"{i}a", f"{i}b"))
        return parts


with MAIN:
    D1 = Card("D1")
"""
CARD_CONTACTS = (
    'name one by its position or its numbers: D1.o["1, 1"] is 1a..1b and D1.o["2, 1"] is 2a..2b'
)


@pytest.mark.parametrize(
    ("body", "marker"),
    [
        (
            'with Sheet("S"):\n    with power(DC_24V):\n        with wire(D1.o[1, 1]): load(R1)\n',
            "wire(",
        ),
        ("D1.spare(D1.o[1, 1])\n", "D1.spare("),
        ("R2.pin(Return, D1.o[1, 1])\n", "R2.pin("),
    ],
    ids=["row", "spare", "pin"],
)
def test_several_indexes_on_a_family_are_a_finding(tmp_path: Path, body: str, marker: str) -> None:
    finding = refused(record_text(tmp_path, CARD + body))
    path = tmp_path / "panel.py"
    assert (finding.code, finding.where.line) == ("unknown-part", line_of(path, marker))
    assert finding.message == "D1.o takes one index"
    assert caret_text(finding) == "D1.o[1, 1]"
    # A row names such a part with its index in quotes.
    assert finding.hint == CARD_CONTACTS


def test_an_unknown_index_lists_the_parts_of_the_family(tmp_path: Path) -> None:
    body = 'with Sheet("S"):\n    with power(DC_24V):\n        with wire(D1.o[9]): load(R1)\n'
    caught = refused(record_text(tmp_path, CARD + body))
    assert caught.hint == CARD_CONTACTS


def test_a_family_in_the_list_of_parts_is_written_as_a_row_writes_it(tmp_path: Path) -> None:
    body = 'with Sheet("S"):\n    with power(DC_24V):\n        with wire(D1.oo): load(R1)\n'
    caught = refused(record_text(tmp_path, CARD + body))
    assert caught.hint == 'use one of its parts: o["1, 1"], o["2, 1"]'


def test_a_family_in_the_parts_of_an_unknown_pin_is_written_as_pin_reads_it(
    tmp_path: Path,
) -> None:
    caught = refused(record_text(tmp_path, CARD + 'D1.spare("zz")\n'))
    # Each name is quoted, because its index holds a comma.
    assert caught.hint == 'use a pin (1a, 1b, 2a, 2b) or a part ("o[1, 1]", "o[2, 1]")'
    _, project = record_text(tmp_path, CARD + 'D1.spare("o[1, 1]", "o[2, 1]")\n')
    assert [decl.pins for decl in project.spare_decls] == [("1a", "1b", "2a", "2b")]


@pytest.mark.parametrize(
    ("row", "hint"),
    [
        ('D1.o["1, 1"]("9")[2]', 'write D1.o["1, 1"]("9")'),
        ('D1.o("9")["1, 1"]', 'write D1.o["1, 1"]("9")'),
    ],
)
def test_a_hint_writes_a_quoted_index_with_its_wire_number(
    tmp_path: Path, row: str, hint: str
) -> None:
    body = f'with Sheet("S"):\n    with power(DC_24V):\n        with wire({row}): load(R1)\n'
    caught = refused(record_text(tmp_path, CARD + body))
    assert caught.hint == hint


def test_a_screw_after_a_dot_keeps_the_list_of_parts_for_a_row(tmp_path: Path) -> None:
    # A row can't name a screw, so the hint still lists the parts that a row can name.
    body = (
        'with MAIN:\n    C1 = Contactor("C1")\n'
        'with Sheet("S"):\n    with power(DC_24V):\n        with wire(C1.A1): load(R1)\n'
    )
    caught = refused(record_text(tmp_path, body))
    hint = caught.hint
    assert hint.startswith('A1 is a screw of C1, not a part: write C1["A1"] in power() or ret=')
    assert ", or name one of its parts in a row: " in hint
    assert "coil" in hint.split("in a row: ")[1].split(", ")
