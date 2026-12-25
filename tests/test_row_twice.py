"""A row that the drawing has twice is a `row-twice` warning at the second one."""

from __future__ import annotations

from pathlib import Path

import pytest
from ground_rows import FED, MOTOR, drawing
from test_build import caret_text
from test_resolve import reverse

import ferrule
from ferrule.findings import Finding

RELAYS = (
    "with MAIN:\n"
    "    R1, R2 = (ControlRelay(f'R{n}').spare('contact') for n in (1, 2))\n"
    "    CR1 = ControlRelay('CR1')\n"
    "    CB1 = Breaker('CB1', poles=1)\n"
    "    X2 = Strip('X2', P=Bank(4))"
)
START = "with power(X1[1], ret=N): load(R1)"

# The devices, the rows, the text at the caret, and the lines of the two rows, counted from the
# first row.
TWICE = {
    "a load in one block": (
        RELAYS,
        "with power(P, ret=N):\n    load(R1)\n    load(R1)",
        "load(R1)",
        [3, 2],
    ),
    "a load in two blocks": (
        RELAYS,
        "with power(P, ret=N): load(R1)\nwith power(P, ret=N): load(R1)",
        "load(R1)",
        [2, 1],
    ),
    "a ground row": (
        MOTOR,
        f"{FED}\nwith power(PE): feed(M1.earth)\nwith power(PE): feed(M1.earth)",
        "feed(M1.earth)",
        [3, 2],
    ),
    "a ground row through a terminal and a core": (
        MOTOR,
        f"{FED}\n" + "with power(PE), wire(X1.PE, W1.GNYE): feed(M1.earth)\n" * 2,
        "feed(M1.earth)",
        [3, 2],
    ),
    "a row to a terminal": (
        RELAYS,
        f"with power(P): feed(X1[1])\nwith power(P): feed(X1[1])\n{START}",
        "feed(X1[1])",
        [2, 1],
    ),
    "a row to a bank": (
        RELAYS,
        "with power(P): feed(X2.P)\nwith power(P): feed(X2.P)\nwith power(X2.P, ret=N): load(R1)",
        "feed(X2.P)",
        [2, 1],
    ),
    "a load after one contact": (
        RELAYS,
        "with power(P, ret=N):\n    load(CR1)\n    with wire(CR1.contact):\n"
        "        load(R1)\n        load(R1)",
        "load(R1)",
        [5, 4],
    ),
    "a load on three lines": (
        f"{MOTOR}.pin(Earth, PE)",
        "with power(L1, L2, L3): load(M1)\nwith power(L1, L2, L3): load(M1)",
        "load(M1)",
        [2, 1],
    ),
    "one header and a header in a header": (
        RELAYS,
        "with power(P, ret=N):\n    with wire(X1[1], X1[2]): load(R1)\n"
        "    with wire(X1[1]):\n        with wire(X1[2]): load(R1)",
        "load(R1)",
        [4, 2],
    ),
    "a row that a loop writes twice": (
        RELAYS,
        "with power(P, ret=N):\n    for _ in range(2): load(R1)",
        "load(R1)",
        [2],
    ),
}

# Rows that share a load or a start and differ in one thing.
DIFFERENT = {
    "two loads in parallel": "with power(P, ret=N):\n    load(R1)\n    load(R2)",
    "another start": f"with power(P): feed(X1[1])\nwith power(P, ret=N): load(R1)\n{START}",
    "another terminal": f"with power(P), wire(X1[2]): feed(X1[1])\nwith power(P): feed(X1[1])\n{START}",
    "another ret=": "with power(P, ret=N): load(R1)\nwith power(P): load(R1)",
    "another comment": (
        "with power(P, ret=N):\n    comment('one')\n    load(R1)\n    comment('two')\n    load(R1)"
    ),
}


def findings(tmp_path: Path, text: str, turned: bool = False) -> list[Finding]:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    return ferrule.build(reverse(project) if turned else project).findings


@pytest.mark.parametrize("turned", [False, True], ids=["in order", "reversed"])
@pytest.mark.parametrize("name", TWICE)
def test_the_second_of_two_equal_rows_gets_a_warning(
    tmp_path: Path, name: str, turned: bool
) -> None:
    devices, rows, caret, lines = TWICE[name]
    text = drawing(devices, rows)
    sheet = text[: text.index('with Sheet("S")')].count("\n") + 1
    (found,) = [f for f in findings(tmp_path, text, turned) if f.code == "row-twice"]
    assert found.level == "warning"
    assert caret_text(found) == caret
    assert [frame.where.line - sheet for frame in found.frames] == lines


@pytest.mark.parametrize("name", DIFFERENT)
def test_rows_that_differ_in_one_thing_are_no_repeat(tmp_path: Path, name: str) -> None:
    found = findings(tmp_path, drawing(RELAYS, DIFFERENT[name]))
    assert "row-twice" not in {f.code for f in found}


@pytest.mark.parametrize(
    "rows",
    [
        "with power(P, ret=N), wire(CR1.contact): load(R1)\n" * 2,
        f"with power(P): feed(CB1)\nwith power(P): feed(CB1)\n{START.replace('X1[1]', 'CB1')}",
    ],
    ids=["a contact", "a feed()"],
)
def test_a_part_in_two_rows_has_its_own_finding_and_no_other(tmp_path: Path, rows: str) -> None:
    codes = [f.code for f in findings(tmp_path, drawing(RELAYS, rows))]
    assert "contact-twice" in codes and "row-twice" not in codes
