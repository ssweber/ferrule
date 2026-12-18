"""A statement that the recorder can't record is one finding, and the build goes on (#163, #230).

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
from ferrule import Finding

HEAD = """\
from ferrule import *
from ferrule.hardware.automationdirect import PH50MLI
from ferrule.hardware.generic import *
MAIN = Location("Main")
DC_24V = Rail("DC_24V")
DC_0V = Rail("DC_0V")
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
    "an unknown pin in .unused()": (
        ROWS + 'R2.unused("Z9")  # here\n',
        "unknown-pin",
        '"Z9"',
        "use a pin (A1, A2, 13, 14) or a part (coil, contact)",
    ),
    "a wire outside a power": (
        ROWS.replace(
            '    with power(DC_24V, ret=DC_0V):\n        with wire(LS1):\n            load(R1)\n',
            "    with wire(LS1):  # here\n        load(R1)\n    with power(DC_24V, ret=DC_0V):\n",
        ),
        "wire-outside-power",
        "wire(LS1)",
        "put it in one: with power(DC_24V): with wire(...): ...",
    ),
    "an option value that the type does not allow": (
        "with MAIN:\n    C1 = Contactor('C1', aux='NX')  # here\n"
        + ROWS
        + "    with power(DC_24V, ret=DC_0V):\n        with wire(C1.aux):\n            load(C1)\n",
        "option-value",
        "aux='NX'",
        "give aux one of 'NO', 'NC', None",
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
        'declare it inside one: with MAIN: LS9 = LimitSwitch("LS9", ...)',
    ),
    "a strip outside a Location block": (
        "TB3 = Strip('TB3', [Terminals(4)])  # here\n"
        + ROWS
        + "    with power(DC_24V, ret=DC_0V):\n        with wire(TB3[1]):\n            load(R1)\n",
        "outside-location",
        "Strip('TB3', [Terminals(4)])",
        'declare it inside one: with MAIN: TB3 = Strip("TB3")',
    ),
    "a bank name that Python cannot use": (
        "with MAIN:\n    TB2 = Strip('TB2', [Bank('2x', 3)])  # here\n"
        + ROWS,
        "strip-item",
        "Strip('TB2', [Bank('2x', 3)])",
        'use a short Python name for the bank, such as Bank("P", 6)',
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
    assert [(f.code, f.where.line) for f in findings] == [
        ("wrong-verb", line_of(path, "# other"))
    ]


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
    body = (
        "from ferrule.hardware.automationdirect import *\n"
        "K = RS4N_DE('K')  # here\n" + ROWS
    )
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
