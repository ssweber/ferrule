"""Rows that end at one load or input of one line are an `ends-meet` warning, with the `Or` to write."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest
from test_build import caret_text
from test_resolve import reverse

import ferrule
from ferrule import BuiltProject

HEAD = """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", neutral="N", volts="24vdc")
P2, N2 = Rail.supply("P2", neutral="N2", volts="24vdc")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PE = Rail.earth("PE")
with Location("Panel"):
    R1, R2, R3 = (ControlRelay(f"R{n}", contacts="NO NC") for n in (1, 2, 3))
    PL1, CS1 = PilotLight("PL1"), CurrentSwitch("CS1")
    TB = Strip("TB", T=Terminals(4, wires=4))
    PLC1 = C0_10DD2E_D("PLC1")
    F, R = Contactor("F"), Contactor("R")
    FU1, FU2 = Fuse("FU1"), Fuse("FU2")
with Location("Machine"):
    LS1, LS2, LS3, LS4 = (LimitSwitch(f"LS{n}") for n in (1, 2, 3, 4))
    PX1, PX2 = (Sensor(f"PX{n}").pin("BU", N) for n in (1, 2))
    M1 = Motor("M1").pin(Earth, PE)
"""

WORDS = (
    "write one header with an Or that has a branch for each of these rows, such as "
    "Or(PB1, And(A, PB2)), and put each of their rows in it once. Begin a branch with a name "
    "from `as` when its row starts at another point, or when other rows use that point too"
)

# The rows, the ends that several of them have, the other ends that the message names, the lines of
# the rows counted from the first one, the header in the hint, and the rows of a user who did what
# the hint says. With no header, the hint is in words.
MEET = {
    "two rows of one block": (
        "with power(P, ret=N):\n    with wire(LS1.no): load(R1)\n    with wire(LS2.no): load(R1)",
        ("R1", None),
        [3, 2],
        "wire(Or(LS1.no, LS2.no))",
        "with power(P, ret=N):\n    with wire(Or(LS1.no, LS2.no)): load(R1)",
    ),
    "three rows with several places, a wire number and an Or": (
        "with power(P, ret=N):\n    with wire(LS1.no, R2.contact[1]): load(R1)\n"
        '    with wire(LS2.no("7")): load(R1)\n    with wire(Or(LS3.no, LS4.no)): load(R1)',
        ("R1", None),
        [3, 2, 4],
        'wire(Or(And(LS1.no, R2.contact[1]), LS2.no("7"), Or(LS3.no, LS4.no)))',
        "with power(P, ret=N):\n"
        '    with wire(Or(And(LS1.no, R2.contact[1]), LS2.no("7"), Or(LS3.no, LS4.no))): load(R1)',
    ),
    "elements of a list": (
        "SW = [LS1, LS2]\nwith power(P, ret=N):\n    with wire(SW[0].no): load(R1)\n"
        "    with wire(SW[1].no): load(R1)",
        ("R1", None),
        [4, 3],
        "wire(Or(SW[0].no, SW[1].no))",
        "SW = [LS1, LS2]\nwith power(P, ret=N):\n    with wire(Or(SW[0].no, SW[1].no)): load(R1)",
    ),
    "an input": (
        "with power(P):\n    with wire(LS1.no): sense(PLC1.x[1])\n    with wire(LS2.no): sense(PLC1.x[1])",
        ("PLC1.x[1]", None),
        [3, 2],
        "wire(Or(LS1.no, LS2.no))",
        "with power(P):\n    with wire(Or(LS1.no, LS2.no)): sense(PLC1.x[1])",
    ),
    "a relay and its lamp": (
        "with power(P, ret=N):\n    with wire(LS1.no):\n        load(R1)\n        load(PL1)\n"
        "    with wire(LS2.no):\n        load(R1)\n        load(PL1)",
        ("R1 and PL1", None),
        [6, 3, 4, 7],
        "wire(Or(LS1.no, LS2.no))",
        "with power(P, ret=N):\n    with wire(Or(LS1.no, LS2.no)), chain():\n"
        "        load(R1)\n        load(PL1)",
    ),
    "a load in one header only": (
        "with power(P, ret=N):\n    with wire(LS1.no): load(R1)\n"
        "    with wire(LS2.no):\n        load(R1)\n        load(R2)",
        ("R1", "R2"),
        [4, 2],
        "wire(Or(LS1.no, LS2.no))",
        "with power(P, ret=N):\n    with wire(Or(LS1.no, LS2.no)), chain():\n"
        "        load(R1)\n        load(R2)",
    ),
    "a header with a comment for each row": (
        "with power(P, ret=N):\n    comment('one')\n    with wire(LS1.no): load(R1)\n"
        "    comment('two')\n    with wire(LS2.no): load(R1)",
        ("R1", None),
        [5, 3],
        "wire(Or(LS1.no, LS2.no))",
        "with power(P, ret=N):\n    comment('one, two')\n    with wire(Or(LS1.no, LS2.no)): load(R1)",
    ),
    "two rows in one header": (
        "with power(P, ret=N), wire(LS3.no):\n    with wire(LS1.no): load(R1)\n"
        "    with wire(LS4.no):\n        with wire(LS2.no): load(R1)",
        ("R1", None),
        [4, 2],
        None,
        "with power(P, ret=N), wire(LS3.no):\n    with wire(Or(LS1.no, And(LS4.no, LS2.no))): load(R1)",
    ),
    "a contact that another row needs": (
        "with power(P, ret=N):\n    with wire(LS1.no): load(R1)\n    with wire(LS2.no):\n"
        "        load(R2)\n        with wire(LS3.no): load(R1)",
        ("R1", None),
        [5, 2],
        None,
        "with power(P, ret=N):\n    with wire(LS2.no) as A: load(R2)\n"
        "    with wire(Or(LS1.no, And(A, LS3.no))): load(R1)",
    ),
    "rows that a loop writes with one line": (
        "with power(P, ret=N):\n    for switch in (LS1, LS2):\n        with wire(switch.no): load(R1)",
        ("R1", None),
        [3],
        None,
        "with power(P, ret=N):\n    with wire(Or(LS1.no, LS2.no)): load(R1)",
    ),
    "one name for two devices": (
        "with power(P, ret=N):\n    s = LS1\n    with wire(s.no): load(R1)\n    s = LS2\n"
        "    with wire(s.no): load(R1)",
        ("R1", None),
        [5, 3],
        None,
        "with power(P, ret=N):\n    with wire(Or(LS1.no, LS2.no)): load(R1)",
    ),
    "one name for two devices, before two terminals": (
        "with power(P, ret=N):\n    s = LS1\n    with wire(s.no, TB[1]): load(R1)\n    s = LS2\n"
        "    with wire(s.no, TB[2]): load(R1)",
        ("R1", None),
        [5, 3],
        None,
        "with power(P, ret=N):\n    with wire(Or(And(LS1.no, TB[1]), And(LS2.no, TB[2]))): load(R1)",
    ),
    "one name for two relays, with two contacts": (
        "with power(P, ret=N):\n    r = R2\n    with wire(r.contact[1]): load(R1)\n    r = R3\n"
        "    with wire(r.contact[2].nc): load(R1)",
        ("R1", None),
        [5, 3],
        None,
        "with power(P, ret=N):\n    with wire(Or(R2.contact[1], R3.contact[2].nc)): load(R1)",
    ),
    "a relay that holds itself": (
        "with power(P, ret=N):\n    with wire(LS1.no): load(R1)\n    with wire(R1): load(R1)",
        ("R1", None),
        [3, 2],
        "wire(Or(LS1.no, R1))",
        "with power(P, ret=N):\n    with wire(Or(LS1.no, R1)): load(R1)",
    ),
    "contacts of the relays in a list": (
        "RS = [R2, R3]\nwith power(P, ret=N):\n    with wire(RS[0].contact[1]): load(R1)\n"
        "    with wire(RS[1].contact[2].nc): load(R1)",
        ("R1", None),
        [4, 3],
        "wire(Or(RS[0].contact[1], RS[1].contact[2].nc))",
        "RS = [R2, R3]\nwith power(P, ret=N):\n"
        "    with wire(Or(RS[0].contact[1], RS[1].contact[2].nc)): load(R1)",
    ),
    "a start at two fuses that feed other loads too": (
        "with power(P, ret=N):\n    with wire(FU1) as A: load(R2)\n"
        "    with wire(FU2) as B: load(PL1)\n"
        "with power(A, ret=N), wire(LS1.no): load(R1)\nwith power(B, ret=N), wire(LS2.no): load(R1)",
        ("R1", None),
        [5, 4],
        None,
        "with power(P, ret=N):\n    with wire(FU1) as A: load(R2)\n"
        "    with wire(FU2) as B: load(PL1)\n"
        "    with wire(Or(And(A, LS1.no), And(B, LS2.no))): load(R1)",
    ),
    "a sensor at the end of a header": (
        "with power(P, ret=N):\n    with wire(LS1.no, CS1.line): load(R1)\n"
        "    with wire(LS2.no): load(R1)",
        ("R1", None),
        [3, 2],
        None,
        "with power(P, ret=N):\n    with wire(Or(And(CS1.line, LS1.no), LS2.no)): load(R1)",
    ),
    "a sensor before a contact": (
        "with power(P, ret=N):\n    with wire(CS1.line, LS1.no): load(R1)\n"
        "    with wire(LS2.no): load(R1)",
        ("R1", None),
        [3, 2],
        "wire(Or(And(CS1.line, LS1.no), LS2.no))",
        "with power(P, ret=N):\n    with wire(Or(And(CS1.line, LS1.no), LS2.no)): load(R1)",
    ),
    "two blocks": (
        "with power(P, ret=N), wire(LS1.no): load(R1)\nwith power(P, ret=N), wire(LS2.no): load(R1)",
        ("R1", None),
        [2, 1],
        None,
        "with power(P, ret=N), wire(Or(LS1.no, LS2.no)): load(R1)",
    ),
    "a start at two terminals": (
        "with power(P):\n    feed(TB[1])\n    feed(TB[2])\n"
        "with power(TB[1], ret=N), wire(LS1.no): load(R1)\n"
        "with power(TB[2], ret=N), wire(LS2.no): load(R1)",
        ("R1", None),
        [5, 4],
        None,
        "with power(P):\n    feed(TB[1])\n    feed(TB[2])\n"
        "with power(TB[1], ret=N), wire(LS1.no) as A: ...\n"
        "with power(TB[2], ret=N), wire(Or(A, LS2.no)): load(R1)",
    ),
    "a header with a name": (
        "with power(P, ret=N):\n    with wire(LS1.no): load(R1)\n"
        "    with wire(LS2.no) as A: load(R1)\nwith power(A, ret=N): load(R2)",
        ("R1", None),
        [3, 2],
        None,
        "with power(P, ret=N):\n    with wire(LS2.no) as A: ...\n    with wire(Or(LS1.no, A)): load(R1)\n"
        "with power(A, ret=N): load(R2)",
    ),
    "a start at a contact, and at a named point": (
        "with power(P):\n    feed(R2.contact[1])\n    with wire(LS1.no) as A: ...\n"
        "with power(R2.contact[1], ret=N): load(R1)\nwith power(A, ret=N): load(R1)",
        ("R1", None),
        [5, 4],
        None,
        "with power(P, ret=N):\n    with wire(Or(R2.contact[1], LS1.no)): load(R1)",
    ),
    "a row that the drawing has twice": (
        "with power(P, ret=N):\n    with wire(LS1.no): load(R1)\n    with wire(LS2.no):\n"
        "        load(R1)\n        load(R1)",
        ("R1", None),
        [4, 2, 5],
        "wire(Or(LS1.no, LS2.no))",
        "with power(P, ret=N):\n    with wire(Or(LS1.no, LS2.no)): load(R1)",
    ),
}

# The rows, and the finding that they have in place of `ends-meet`.
OTHERS = {
    "an Or": ("with power(P, ret=N), wire(Or(LS1.no, LS2.no)): load(R1)", None),
    "an Or whose branches end at terminals": (
        "with power(P, ret=N), wire(Or(And(LS1.no, TB[1]), And(LS2.no, TB[2]))): load(R1)",
        None,
    ),
    "a reversing pair": (
        "with power(L1, L2, L3), wire(F): load(M1)\nwith power(L3, L2, L1), wire(R): load(M1)",
        "contactors-both-on",
    ),
    "rows to a terminal": (
        "with power(P):\n    with wire(LS1.no): feed(TB[1])\n    with wire(LS2.no): feed(TB[1])\n"
        "with power(TB[1], ret=N): load(R1)",
        "paths-meet",
    ),
    "rows through one terminal": (
        "with power(P, ret=N):\n    with wire(LS1.no, TB[1]): load(R1)\n"
        "    with wire(LS2.no, TB[1]): load(R1)",
        "paths-meet",
    ),
    "one row twice": ("with power(P, ret=N):\n    load(R1)\n    load(R1)", "row-twice"),
    "two comments": (
        "with power(P, ret=N):\n    comment('one')\n    load(R1)\n    comment('two')\n    load(R1)",
        None,
    ),
    "one contact in both rows": (
        "with power(P, ret=N):\n    with wire(LS1.no): load(R1)\n    with wire(LS1.no): load(R1)",
        "contact-twice",
    ),
    "a wire past the contact": (
        "with power(P, ret=N):\n    with wire(LS1.no): load(R1)\n    load(R1)",
        "bypassed",
    ),
    "two sensors at one input": (
        "with power(P), wire(PX1): sense(PLC1.x[1])\nwith power(P), wire(PX2): sense(PLC1.x[1])",
        "rows-joined",
    ),
    "two sensors, and a switch after one of them": (
        "with power(P), wire(PX1): sense(PLC1.x[1])\nwith power(P), wire(PX2, LS1.no): sense(PLC1.x[1])",
        "outputs-both-on",
    ),
    "both sides of a supply": (
        "with power(P), wire(LS1.no): load(R1)\nwith power(N), wire(LS2.no): load(R1)",
        "short-when-closed",
    ),
    "both sides of a supply, by contacts that never close together": (
        "with power(P), wire(R2.contact[1]): load(R1)\n"
        "with power(N), wire(R2.contact[2].nc): load(R1)",
        None,
    ),
    "terminals and no contact": (
        "with power(P, ret=N):\n    with wire(TB[1]): load(R1)\n    with wire(TB[2]): load(R1)",
        None,
    ),
    "a wire past a contact, behind another one": (
        "with power(P, ret=N), wire(LS3.no):\n    with wire(LS1.no): load(R1)\n    load(R1)",
        "bypassed",
    ),
    "two supplies": (
        "with power(P, ret=N), wire(LS1.no): load(R1)\nwith power(P2, ret=N), wire(LS2.no): load(R1)",
        None,
    ),
}


def build(tmp_path: Path, rows: str, turned: bool = False) -> BuiltProject:
    path = tmp_path / "panel.py"
    lines = "".join(f"    {line}\n" for line in rows.splitlines())
    path.write_text(f'{HEAD}with Sheet("S"):\n{lines}', encoding="utf-8")
    project = ferrule.record(path)
    assert project.findings == []
    return ferrule.build(reverse(project) if turned else project)


def bad(built: BuiltProject) -> Counter[tuple[str, str]]:
    """Return the errors and the warnings of *built* but `ends-meet`."""
    return Counter(
        (f.code, f.problem)
        for f in built.findings
        if f.level != "info" and f.code not in ("ends-meet", "row-twice")
    )


@pytest.mark.parametrize("turned", [False, True], ids=["in order", "reversed"])
@pytest.mark.parametrize("name", MEET)
def test_rows_that_end_at_one_device_get_one_warning(
    tmp_path: Path, name: str, turned: bool
) -> None:
    rows, (ends, others), lines, header, _ = MEET[name]
    (found,) = [f for f in build(tmp_path, rows, turned).findings if f.code == "ends-meet"]
    assert found.level == "warning"
    assert found.problem == (
        f"More than one row ends at {ends}. The sheets draw the end of each row, so one device "
        "looks like several."
    ) + (
        f" One wire joins these rows, so each of their contacts switches {others} too."
        if others
        else ""
    )
    assert caret_text(found).endswith(f"({ends.split()[0]})")
    sheet = HEAD.count("\n") + 1
    assert [frame.where.line - sheet for frame in found.frames] == lines
    assert found.hint == (
        f"write {header} in place of these headers, and put each of their rows in it once"
        if header
        else WORDS
    )


@pytest.mark.parametrize("name", MEET)
def test_a_user_who_follows_the_hint_has_the_same_circuits(tmp_path: Path, name: str) -> None:
    rows, _, _, header, followed = MEET[name]
    assert header is None or header in followed
    before, after = build(tmp_path, rows), build(tmp_path, followed)
    assert not {f.code for f in after.findings} & {"ends-meet", "row-twice"}
    assert bad(after) <= bad(before)
    circuits = [{frozenset(map(str, p.pins)) for p in built.points} for built in (before, after)]
    assert circuits[0] == circuits[1]


@pytest.mark.parametrize("name", OTHERS)
def test_rows_with_another_answer_get_no_warning(tmp_path: Path, name: str) -> None:
    rows, code = OTHERS[name]
    codes = {f.code for f in build(tmp_path, rows).findings}
    assert "ends-meet" not in codes
    assert code is None or code in codes
