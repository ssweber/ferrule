"""A statement that the recorder can't record is one finding, and the build goes on.

Each case writes one mistake into a small drawing that has one other
mistake: `sense(LS2)` on a limit switch, which is `wrong-verb`. The build
must report both, and nothing else. So the statement that the recorder
leaves out adds no second finding, such as an unconnected pin.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import ferrule
from ferrule.cli import main
from ferrule.findings import Finding

HEAD = """\
from ferrule import *
from ferrule.hardware.automationdirect import PH50MLI
from ferrule.hardware.generic import *
MAIN = Location("Main")
(DC_24V,) = Rail.supply("DC_24V")
(DC_0V,) = Rail.supply("DC_0V")
with MAIN:
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1")
    R2 = ControlRelay("R2")
"""

ROWS = """\
with Sheet("S"):
    with power(DC_24V, ret=DC_0V):
        with wire(LS1):
            load(R1)
        with wire(R1.contact):
            load(R2)
        with wire(R2.contact):
            sense(LS2)  # other
"""

# Each case: the drawing after HEAD, the code, the marker on the line of the finding, the
# text that the caret underlines, and the hint.
CASES = {
    "an unknown part in a wire header": (
        ROWS.replace("wire(R1.contact):", "wire(R1.contakt):  # here"),
        "unknown-part",
        "contakt",
        "use one of its parts: coil, contact",
    ),
    "an unknown part in load()": (
        ROWS.replace("load(R1)", "load(R1.coyl)  # here"),
        "unknown-part",
        "coyl",
        "use one of its parts: coil, contact",
    ),
    "an index on a part": (
        ROWS.replace("wire(R1.contact):", "wire(R1.contact[2]):  # here"),
        "unknown-part",
        "R1.contact[2]",
        "write R1.contact",
    ),
    "an unknown screw in .pin()": (
        ROWS + 'R2.pin(Return, R1["Z9"])  # here\n',
        "unknown-pin",
        '"Z9"',
        "name one of its pins by its label: A1, A2, 13, 14",
    ),
    "an unknown pin in .spare()": (
        ROWS + 'R2.spare("Z9")  # here\n',
        "unknown-pin",
        '"Z9"',
        "use a pin (A1, A2, 13, 14) or a part (coil, contact)",
    ),
    "a wire outside a power": (
        ROWS.replace(
            "    with power(DC_24V, ret=DC_0V):\n        with wire(LS1):\n            load(R1)\n",
            "    with wire(LS1):  # here\n        load(R1)\n    with power(DC_24V, ret=DC_0V):\n",
        ),
        "wire-outside-power",
        "wire(LS1)",
        "put it in one: with power(...), wire(...): ...",
    ),
    "an option value that the type does not allow": (
        "with MAIN:\n    C1 = Contactor('C1', aux='NX')  # here\n"
        + ROWS
        + "    with power(DC_24V, ret=DC_0V):\n        with wire(C1.aux):\n            load(C1)\n",
        "option-value",
        "aux='NX'",
        "write each contact as NO, NC, SPDT, DPDT, 3PDT or 4PDT, in physical order, "
        'such as aux="NO NO NC"',
    ),
    "a voltage that fits no tap": (
        "with MAIN:\n    T1 = PH50MLI('T1', primary='600vac', secondary='120vac')  # here\n"
        + ROWS
        + "    with power(T1.x1, ret=T1.x2):\n        with wire(LS1):\n            load(R1)\n",
        "option-value",
        "primary='600vac'",
        'give primary "480vac" or "460vac" or "440vac" or "240vac" or "230vac" or "220vac" '
        'or "208vac" or "200vac"',
    ),
    "a device outside a Location block": (
        "LS9 = LimitSwitch('LS9')  # here\n"
        + ROWS
        + "    with power(DC_24V, ret=DC_0V):\n        with wire(LS9):\n            load(R1)\n",
        "outside-location",
        "LimitSwitch('LS9')",
        "declare it inside one, such as with MAIN: LS9 = LimitSwitch('LS9')",
    ),
    "a strip outside a Location block": (
        "TB3 = Strip('TB3', T=Terminals(4))  # here\n"
        + ROWS
        + "    with power(DC_24V, ret=DC_0V):\n        with wire(TB3[1]):\n            load(R1)\n",
        "outside-location",
        "Strip('TB3', T=Terminals(4))",
        "declare it inside one, such as with MAIN: TB3 = Strip('TB3', T=Terminals(4))",
    ),
    "a group name that Python cannot use": (
        "with MAIN:\n    TB2 = Strip('TB2', **{'2x': Bank(3)})  # here\n" + ROWS,
        "strip-item",
        "Strip('TB2', **{'2x': Bank(3)})",
        "give the group a short Python name, such as P=Bank(6) or V24=Terminals(1)",
    ),
}


def build(tmp_path: Path, body: str) -> tuple[Path, list[Finding]]:
    path = tmp_path / "panel.py"
    path.write_text(HEAD + body, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    return path, [f for f in built.findings if f.level != "info"]


def line_of(path: Path, marker: str) -> int:
    lines = path.read_text(encoding="utf-8").splitlines()
    return next(i for i, text in enumerate(lines, 1) if marker in text)


def underlined(finding: Finding) -> str:
    frame = finding.frames[0]
    assert frame.caret is not None
    row, col, length = frame.caret
    return frame.lines[row][col : col + length]


def test_the_drawing_with_only_the_other_mistake_has_one_finding(tmp_path: Path) -> None:
    path, findings = build(tmp_path, ROWS)
    assert [(f.code, f.where.line) for f in findings] == [("wrong-verb", line_of(path, "# other"))]


@pytest.mark.parametrize(("body", "code", "token", "hint"), CASES.values(), ids=list(CASES))
def test_a_statement_the_recorder_cant_record_is_one_finding(
    tmp_path: Path, body: str, code: str, token: str, hint: str
) -> None:
    path, findings = build(tmp_path, body)
    assert sorted((f.code, f.where.line) for f in findings) == sorted(
        [(code, line_of(path, "# here")), ("wrong-verb", line_of(path, "# other"))]
    )
    (mistake,) = [f for f in findings if f.code == code]
    assert underlined(mistake) == token
    assert mistake.hint == hint


def test_a_name_bound_to_a_left_out_wire_starts_nothing(tmp_path: Path) -> None:
    # The wire names an unknown part, so P is a stand-in, and power(P) records nothing.
    body = ROWS + (
        "    with power(DC_24V, ret=DC_0V):\n"
        "        with wire(LS1.nope) as P:  # here\n"
        "            pass\n"
        "    with power(P):\n"
        "        with wire(LS1):\n"
        "            load(R1)\n"
    )
    path, findings = build(tmp_path, body)
    assert sorted((f.code, f.where.line) for f in findings) == sorted(
        [("unknown-part", line_of(path, "# here")), ("wrong-verb", line_of(path, "# other"))]
    )


def test_a_stand_in_takes_a_call_an_index_and_a_tilde_with_no_second_finding(
    tmp_path: Path,
) -> None:
    body = ROWS.replace("wire(R1.contact):", 'wire(~R1.contakt.more[3]("5")):  # here')
    path, findings = build(tmp_path, body)
    assert sorted((f.code, f.where.line) for f in findings) == sorted(
        [("unknown-part", line_of(path, "# here")), ("wrong-verb", line_of(path, "# other"))]
    )


def test_a_left_out_row_connects_nothing_in_its_place(tmp_path: Path) -> None:
    # Without its first item, the row would join DC_24V to R2's coil. It joins nothing.
    path = tmp_path / "panel.py"
    path.write_text(HEAD + ROWS.replace("wire(R1.contact)", "wire(R1.contakt)"), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert not [w for w in built.wires if "R2:A1" in (str(w.start), str(w.end))]


def test_a_device_that_a_left_out_part_class_makes_has_no_finding_of_its_own(
    tmp_path: Path,
) -> None:
    # RS4N_DE mounts four RB105_DE relays in its __post_init__. They are left out with it.
    body = "from ferrule.hardware.automationdirect import *\nK = RS4N_DE('K')  # here\n" + ROWS
    path, findings = build(tmp_path, body)
    assert sorted((f.code, f.where.line) for f in findings) == sorted(
        [("outside-location", line_of(path, "# here")), ("wrong-verb", line_of(path, "# other"))]
    )


def test_the_command_reports_a_stand_in_and_goes_on(tmp_path: Path, capsys) -> None:  # noqa: ANN001
    path = tmp_path / "panel.py"
    path.write_text(HEAD + ROWS.replace("load(R1)", "load(R1.coyl)"), encoding="utf-8")
    assert main(["check", str(path), "--concise"]) == 1
    out = capsys.readouterr().out
    assert "error[unknown-part]" in out
    assert "error[wrong-verb]" in out


# Each case puts a live item next to a stand-in, in a statement that the recorder leaves out.
# Nothing else uses the item. Each case gives the declarations inside `with MAIN:`, the rows
# after ROWS, and the codes that the item gets once the statement is gone, which the left-out
# statement must hide.
POINT = "    with power(DC_24V, ret=DC_0V):\n        with wire(LS3) as P: pass\n"
LS3 = 'LS3 = LimitSwitch("LS3")'
R5 = 'R5 = ControlRelay("R5").spare("13", "14")'
TB1 = 'TB1 = Strip("TB1", T=Terminals(2))'
FED = "    with power(DC_24V): feed(TB1[1])\n"
BESIDE = {
    "a part in an Or": (
        ['R3 = ControlRelay("R3").spare("A1", "A2")', R5],
        "    with power(DC_24V, ret=DC_0V):\n"
        "        with wire(Or(R3.contact, R1.nope)): load(R5)  # here\n",
        {"unconnected-pin"},
    ),
    "a device in an And": (
        [LS3, R5],
        "    with power(DC_24V, ret=DC_0V):\n"
        "        with wire(And(LS3, R1.nope)): load(R5)  # here\n",
        {"device-unused", "unconnected-pin"},
    ),
    "a device in a header": (
        [LS3, R5],
        "    with power(DC_24V, ret=DC_0V):\n        with wire(LS3, R1.nope): load(R5)  # here\n",
        {"device-unused", "unconnected-pin"},
    ),
    "a device in a row": (
        [LS3, R5],
        "    with power(DC_24V, ret=DC_0V):\n        with wire(LS3): load(R5, R1.nope)  # here\n",
        {"device-unused", "unconnected-pin"},
    ),
    "a point that starts a power block": (
        [LS3, R5],
        POINT + "    with power(P, ret=R1['Z9']): load(R5)  # here\n",
        {"unused-point", "unconnected-pin"},
    ),
    "a point in ret=": (
        [LS3, R5],
        POINT + "    with power(R1.nope, ret=P): load(R5)  # here\n",
        {"unused-point", "unconnected-pin"},
    ),
    "a point that starts a row's power block": (
        [LS3],
        POINT + "    with power(P, ret=DC_0V): load(R1.coyl)  # here\n",
        {"unused-point", "unconnected-pin"},
    ),
    "a point that .pin() targets": (
        [LS3, R5],
        POINT + "R5.pin('Z1', P)  # here\n",
        {"unused-point", "unconnected-pin"},
    ),
    "a terminal in the lines of a power block": (
        [TB1, R5],
        FED + "    with power((TB1[1], R1.nope), ret=DC_0V): load(R5)  # here\n",
        {"not-started", "unconnected-pin"},
    ),
    "a terminal in the lines that .pin() targets": (
        [TB1, R5],
        FED + "R5.pin(('A1', 'A2'), (TB1[1], R1.nope))  # here\n",
        {"not-started", "unconnected-pin"},
    ),
    "a block mounted on a left-out device": (
        [
            'C9 = Contactor("C9", aux="N0")',
            'AX1 = AuxBlock("AX1", aux="NO")',
            "C9.mount(AX1)  # here",
        ],
        "",
        {"device-unused"},
    ),
    "a block with no tag mounted on a left-out device": (
        ['C9 = Contactor("C9", aux="N0")', "AX1 = AuxBlock(aux='NO')", "C9.mount(AX1)  # here"],
        "",
        {"device-unused", "untagged"},
    ),
    "a block in a stack with a left-out device": (
        [
            'C1 = Contactor("C1")',
            'AX2 = AuxBlock("AX2", aux="NO")',
            "C1.mount([AuxBlock('AX3', aux='NO', leads=R1.nope), AX2])  # here",
            "C1.spare()",
        ],
        "",
        {"device-unused"},
    ),
}


@pytest.mark.parametrize(("decls", "rows", "hidden"), BESIDE.values(), ids=list(BESIDE))
def test_a_left_out_statement_hides_what_it_names_from_the_checks(
    tmp_path: Path, decls: list[str], rows: str, hidden: set[str]
) -> None:
    text = "".join(f"    {d}\n" for d in decls) + ROWS + rows
    path, findings = build(tmp_path, text)
    recorder = [f for f in findings if f.code != "wrong-verb"]
    # The one finding is the recorder's, or the finding of the device that it left out.
    assert len(recorder) == 1, [str(f) for f in findings]
    assert recorder[0].code in {"unknown-part", "unknown-pin", "option-value"}
    assert [f.where.line for f in findings if f.code == "wrong-verb"] == [line_of(path, "# other")]
    # Without the statement, the checks report the item.
    alone = "\n".join(
        line[: len(line) - len(line.lstrip())] + "pass" if "# here" in line else line
        for line in text.splitlines()
    )
    _, findings = build(tmp_path, alone + "\n")
    assert hidden <= {f.code for f in findings}


MODULE = """\
from ferrule import *
from ferrule.hardware.automationdirect import RS4N_DE
from ferrule.hardware.generic import *
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    H1, H2 = PilotLight("H1"), PilotLight("H2")
    m = RS4N_DE("K1-4").{module}
{pins}with Sheet("S"):
    with power(P, ret=N):
        load(H2)
{rows}"""


def codes_of(tmp_path: Path, module: str, pins: str = "", rows: str = "") -> list[tuple[str, str]]:
    """Return the code and the message of each finding of MODULE."""
    path = tmp_path / "panel.py"
    path.write_text(MODULE.format(module=module, pins=pins, rows=rows), encoding="utf-8")
    findings = ferrule.build(ferrule.record(path)).findings
    return [(f.code, f.message) for f in findings if f.code != "rating-missing"]


UNKNOWN = ("unknown-part", "RS4N_DE has no part 'coyl'")
NOWHERE = ("block-sheet", "no row names K1-4 and no show= lists it")


@pytest.mark.parametrize(
    ("pins", "rows", "codes"),
    [
        ('H1.pin("X1", P).pin("X2", N)\nm.pin("1", m.coyl)\n', "", [NOWHERE, UNKNOWN]),
        ('H1.pin("X1", m.coyl).pin("X2", N)\nm.pin("1", N)\n', "", [NOWHERE, UNKNOWN]),
        ('H1.pin("X1", P).pin("X2", N)\nm.pin("1", N)\n', "        load(m.coyl)\n", [UNKNOWN]),
        ('H1.pin("X1", P).pin("X2", N)\nm.pin("1", N)\n', "", [NOWHERE]),
    ],
    ids=["its own .pin()", "the .pin() of another device", "a row", "no typo"],
)
def test_a_typo_in_a_pin_does_not_put_the_block_on_a_sheet(
    tmp_path: Path, pins: str, rows: str, codes: list[tuple[str, str]]
) -> None:
    module = 'pin("2..4", N).spare("5..8", "ch[1..4]")'
    assert sorted(codes_of(tmp_path, module, pins, rows)) == sorted(codes)


@pytest.mark.parametrize(
    ("wired", "loose"),
    [("5..8", []), ("5..7", [("unconnected-pin", "K1-4:8 is unconnected")])],
    ids=["every other screw wired", "a screw that the row doesn't name"],
)
def test_a_left_out_row_hides_the_screws_that_its_relay_lands_on(
    tmp_path: Path, wired: str, loose: list[tuple[str, str]]
) -> None:
    module = f'pin("1..4", N).pin("{wired}", P).spare("ch[2..4]")'
    rows = "        load(H1)\n        with wire(m.ch[1], H1.nope): load(H2)\n"
    found = codes_of(tmp_path, module, rows=rows)
    assert found == [*loose, ("unknown-part", "PilotLight has no part 'nope'")]


MOUNTED = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    H1 = PilotLight("H1").pin("X2", N)
"""
# Each case: the devices, the statement with the typo, and what the build still reports about the
# device that the misspelled one is mounted on.
TYPOS = {
    "a suppressor on a contactor": (
        's = Suppressor()\nC1 = Contactor("C1").mount(s).spare("poles")',
        'H1.pin("X1", s.nope)',
        ["C1:A1", "C1:A2"],
    ),
    "a suppressor on a contactor with one wire": (
        's = Suppressor()\nC1 = Contactor("C1").mount(s).spare("poles").pin("A1", P)',
        'H1.pin("X1", s.nope)',
        ["C1:A2"],
    ),
    "a relay in a socket": (
        'K1 = ControlRelay("K1").mount(RelaySocket("S1")).pin("A1", P)',
        'K1.pin("A3", N)',
        ["S1:13", "S1:14", "S1:A2"],
    ),
    "an overload on a contactor": (
        'OL1 = Overload("OL1").spare("95..98")\nC1 = Contactor("C1").mount(OL1).spare("coil")',
        'H1.pin("X1", OL1.tripp)',
        ["C1:1L1", "C1:3L2", "C1:5L3"],
    ),
    "a relay in a module": (
        'r = RB105_DE()\nm = RelayModule("K1-4").mount([r]).spare("2..4")',
        'H1.pin("X1", r.nope)',
        ["K1-4:1 "],
    ),
}


@pytest.mark.parametrize(("devices", "typo", "loose"), TYPOS.values(), ids=list(TYPOS))
def test_a_typo_hides_no_pin_of_the_device_under_it(
    tmp_path: Path, devices: str, typo: str, loose: list[str]
) -> None:
    path = tmp_path / "panel.py"
    lines = "".join(f"    {line}\n" for line in [*devices.splitlines(), typo])
    path.write_text(MOUNTED + lines + 'with Sheet("S"):\n    pass\n', encoding="utf-8")
    findings = ferrule.build(ferrule.record(path)).findings
    said = " ".join(f"{f.message} " for f in findings if f.code != "unknown-part")
    assert [pin for pin in loose if pin not in said] == [], [str(f) for f in findings]


def test_a_hint_lists_no_bank_whose_name_a_dot_cant_write(tmp_path: Path) -> None:
    body = (
        "    TB2 = Strip('TB2', **{'2x': Bank(3)}, T=Terminals(2))\n"
        + ROWS
        + ("    with power(DC_24V): feed(TB2.Q)  # here\n")
    )
    path, findings = build(tmp_path, body)
    (unknown,) = [f for f in findings if f.code == "unknown-part"]
    assert unknown.where.line == line_of(path, "# here")
    assert unknown.hint == "name one terminal or bank: TB2[4] to TB2[5]"


@pytest.mark.parametrize(
    "decl",
    [
        'R7 = ControlRelay("R7", leads=R1.nope)',
        'R7 = ControlRelay("R7", R1.nope)',
        "R7 = ControlRelay(R1.nope)",
        'C7 = Contactor("C7", aux=R1.nope)',
        "(X,) = Rail.supply(R1.nope)",
        "TB7 = Strip(R1.nope)",
    ],
)
def test_a_stand_in_as_a_value_gives_no_second_finding(tmp_path: Path, decl: str) -> None:
    path, findings = build(tmp_path, f"    {decl}  # here\n" + ROWS)
    assert sorted((f.code, f.where.line) for f in findings) == sorted(
        [("unknown-part", line_of(path, "# here")), ("wrong-verb", line_of(path, "# other"))]
    )
