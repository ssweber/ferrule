"""One wrong branch of an `Or` gets one finding, wherever the branches end.

The branches of an `Or` meet at one point. Some of them can end at a terminal and others at a
device, and several can end at terminals of their own. The branches come in every order here.
"""

from __future__ import annotations

from itertools import permutations
from pathlib import Path

import pytest
from test_supplies_meet import HEAD, build, meet

import ferrule

# The three branches, and the code and the message of each finding about where rows meet.
WRONG: dict[str, tuple[list[str], list[tuple[str, str]]]] = {
    "a short, with one terminal": (
        ["And(FU1, TB[9])", "FU2", "And(N, D1)"],
        [
            (
                "rows-joined",
                "These lines come from different points, and TB:9 would connect them.",
            )
        ],
    ),
    "a short, with a terminal for each branch": (
        ["And(FU1, TB[9])", "And(FU2, TB[10])", "And(N, D1, TB[11])"],
        [
            (
                "rows-joined",
                "These lines come from different points, and TB:9, TB:10 and TB:11 would "
                "connect them.",
            )
        ],
    ),
    "two outputs, with one terminal": (
        ["And(PX1, TB[9])", "PX2", "LS2.no"],
        [
            (
                "rows-joined",
                "PX1.contact[1] and PX2.contact[1] are solid-state outputs, and TB:9 would join "
                "them in parallel.",
            )
        ],
    ),
    "two outputs and a contact, with one terminal": (
        ["And(PX1, LS1.no, TB[9])", "PX2", "LS2.no"],
        [
            (
                "outputs-both-on",
                "TB:9 joins the solid-state outputs PX1.contact[1] and PX2.contact[1] in parallel "
                "while LS1.no is closed.",
            )
        ],
    ),
}
BYPASSED = ("bypassed", "this branch bypasses the other branches of the Or")
# The second branch is a wire, and `bypassed` says so.
AROUND: dict[str, tuple[list[str], list[tuple[str, str]]]] = {
    "a wire past two switches": (
        ["And(LS1.no, LS2.no, TB[9])", "And(P, TB[9])", "And(LS3.no, LS4.no, TB[9])"],
        [BYPASSED],
    ),
    "a wire, and a wire past a switch": (
        ["TB[9]", "And(LS3.no, TB[9])", "And(LS1.no, LS2.no)"],
        [BYPASSED],
    ),
    # P2 reaches the terminal through LS5, and has a finding of its own.
    "a wire, and a second supply": (
        ["And(LS1.no, LS2.no, TB[9])", "And(P, TB[9])", "And(P2, LS5.no, TB[9])"],
        [BYPASSED, ("supplies-meet", meet("TB:9", "P", "P2"))],
    ),
    # The supply would still be shorted without the wire.
    "a wire, and a short": (
        ["And(FU1, TB[9])", "And(P, TB[9])", "And(N, D1, TB[9])"],
        [BYPASSED, WRONG["a short, with one terminal"][1][0]],
    ),
    # An error of the place doesn't hide what the outputs do.
    "two outputs and a contact, and a short": (
        ["And(PX1, LS1.no, TB[9])", "PX2", "And(FU1, TB[9])", "And(N, D1)"],
        [
            WRONG["two outputs and a contact, with one terminal"][1][0],
            WRONG["a short, with one terminal"][1][0],
        ],
    ),
}
CODES = {"rows-joined", "outputs-both-on", "bypassed", "supplies-meet", "paths-meet"}


def found(tmp_path: Path, branches: list[str]) -> list[list[tuple[str, str]]]:
    """Return the findings for each order of *branches* and of the rows."""
    return [
        sorted((f.code, f.message) for f in built.findings if f.code in CODES)
        for order in permutations(branches)
        for built in build(tmp_path, f"with power(P), wire(Or({', '.join(order)})): load(K1)\n")
    ]


@pytest.mark.parametrize("name", AROUND)
def test_a_mistake_hides_no_other_one(tmp_path: Path, name: str) -> None:
    branches, expected = AROUND[name]
    for each in found(tmp_path, branches):
        assert each == expected


@pytest.mark.parametrize("name", WRONG)
def test_a_wrong_branch_gets_one_finding(tmp_path: Path, name: str) -> None:
    branches, expected = WRONG[name]
    for each in found(tmp_path, branches):
        assert each == expected


@pytest.mark.parametrize("more", ["", "with power(P), wire(LS3.no): feed(TB[9])\n"])
def test_each_wire_that_bypasses_gets_one_error(tmp_path: Path, more: str) -> None:
    """The two wires would join P and P2. The build reports each of them, and leaves it out."""
    rows = more + (
        "with power(P), wire(Or(LS1.no, TB[9])): load(K1)\n"
        "with power(P2), wire(Or(LS2.no, TB[9])): load(K2)\n"
    )
    for built in build(tmp_path, rows):
        codes = sorted(f.code for f in built.findings if f.code in CODES)
        assert codes == ["bypassed", "bypassed"]
        assert all(len(point.rails) < 2 for point in built.points)


@pytest.mark.parametrize(
    "branch", ["And(C1, LS3.no, TB[3])", "And(K2['14'], LS3.no, TB[3])", "And(LS4.nc, S1, TB[3])"]
)
def test_a_wire_beside_a_branch_that_the_build_drops_keeps_its_error(
    tmp_path: Path, branch: str
) -> None:
    path = tmp_path / "panel.py"
    row = f"    with power(P), wire(Or({branch}, And(LS1.no, LS2.no), TB[3])): load(K1)\n"
    path.write_text(HEAD + row, encoding="utf-8")
    codes = [f.code for f in ferrule.build(ferrule.record(path)).findings]
    assert codes.count("bypassed") == 1
    assert "rows-joined" not in codes


def test_a_part_in_a_branch_that_bypasses_the_others_gets_no_second_error(tmp_path: Path) -> None:
    """The branch leads back to the terminal that it starts from, so the build leaves it out."""
    for built in build(
        tmp_path, "with power(P), wire(TB[1], Or(And(LS1.no, TB[1]), LS2.no)): load(K1)\n"
    ):
        found = [f for f in built.errors if "LS1" in f.message or f.code in CODES]
        assert [f.code for f in found] == ["bypassed"]


def test_a_terminal_that_only_the_left_out_wire_feeds_gets_no_second_error(tmp_path: Path) -> None:
    rows = "with power(P), wire(Or(LS1.no, TB[9])): load(K1)\nwith power(TB[9]), wire(LS2.no): load(R7)\n"
    for built in build(tmp_path, rows):
        codes = {f.code for f in built.findings}
        assert "bypassed" in codes
        assert "not-fed" not in codes


def test_a_wire_that_the_build_leaves_out_hides_nothing_at_its_start(tmp_path: Path) -> None:
    """H1 has P on both sides, whatever the wire from LS1 to TB[9] does."""
    rows = (
        "with power(P), wire(LS1.no) as X: ...\n"
        "with power(X, ret=X): load(H1)\n"
        "with power(X), wire(Or(LS2.no, TB[9])): feed(TB[5])\n"
    )
    for built in build(tmp_path, rows):
        assert {"bypassed", "same-supply"} <= {f.code for f in built.findings}
