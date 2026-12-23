"""A page prints the name of a rail only where a line of the page starts or ends at it.

`page_checks.idle_rails()` holds each page of every composed drawing to the
rule. The tests here draw one case each, and check that `idle_rails()` and
the check of the cells each report a page that breaks its rule.
"""

from __future__ import annotations

from dataclasses import replace

import page_checks
import pytest
import test_shapes as shapes
from crossed import cross
from test_grid import without
from ways import WAYS

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.cells import Glyph, Grid
from ferrule.grid.nets import check
from ferrule.grid.sheet import composed
from ferrule.style import Style

# Each case is the rows of a sheet, and the name of each rail that a line starts or ends at.
CASES: dict[str, tuple[str, list[str]]] = {
    "a block with no load": (
        "    with power(P, ret=N1):\n        with wire(LS1): feed(TB[1])\n",
        ["P"],
    ),
    "a load": ("    with power(P, ret=N1):\n        with wire(LS1): load(R1)\n", ["P", "N1"]),
    "a block that holds only a block from another rail": (
        "    with power(P, ret=N1):\n        with power(Q, ret=N2): load(R1)\n",
        ["Q", "N2"],
    ),
    "a block that holds a row and a block from another rail": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1): load(R1)\n"
        "        with power(Q, ret=N2): load(R2)\n",
        ["P", "Q", "N1", "N2"],
    ),
    "an empty block": (
        "    with power(P, ret=N1): ...\n    with power(Q, ret=N2): load(R1)\n",
        ["Q", "N2"],
    ),
    "an empty block in a block": (
        "    with power(P, ret=N1):\n"
        "        with power(Q, ret=N2): ...\n"
        "        with wire(LS1): load(R1)\n",
        ["P", "N1"],
    ),
    "an empty block from a terminal": (
        "    with power(P): feed(TB[1])\n    with power(TB[1], ret=N1): ...\n",
        ["P"],
    ),
    "a block from three terminals that holds only a block from another rail": (
        "    with power(L1, L2, L3): feed(TB[1, 2, 3])\n"
        "    with power(TB[1, 2, 3]):\n"
        "        with power(Q, ret=N2): load(R1)\n",
        ["L1", "L2", "L3", "Q", "N2"],
    ),
    "a row that starts at names in a block from another rail": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X1: load(R1)\n"
        "        with wire(LS2) as X2: load(R2)\n"
        "    with power(Q, ret=N2):\n"
        "        with wire(Or(X1, X2)): load(R3)\n",
        ["P", "N1", "N2"],
    ),
    "a block with rows that start at names and at its rail": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X1: load(R1)\n"
        "        with wire(LS2) as X2: load(R2)\n"
        "    with power(Q, ret=N2):\n"
        "        with wire(Or(X1, X2)): load(R3)\n"
        "        with wire(LS3): load(R4)\n",
        ["P", "Q", "N1", "N2"],
    ),
    "a row that starts at names in the only block from a supply": (
        "    with power(L1, L2, L3): load(PWS1)\n"
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X1: load(R1)\n"
        "        with wire(LS2) as X2: load(R2)\n"
        "    with power(DC, ret=DC0):\n"
        "        with wire(Or(X1, X2)): load(R3)\n",
        ["L1", "L2", "L3", "P", "PWS1 / 24vdc", "N1", "PWS1 / 0vdc"],
    ),
    "an empty block from a terminal on a supply": (
        "    with power(L1, L2, L3): load(PWS1)\n"
        "    with power(DC, ret=DC0):\n"
        "        load(R1)\n"
        "        feed(TB[1])\n"
        "    with power(TB[1], ret=DC0): ...\n",
        ["L1", "L2", "L3", "PWS1 / 24vdc", "PWS1 / 0vdc"],
    ),
    "a row that starts at names in a block from a terminal on a supply": (
        "    with power(L1, L2, L3): load(PWS1)\n"
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X1: load(R1)\n"
        "        with wire(LS2) as X2: load(R2)\n"
        "    with power(DC): feed(TB[1])\n"
        "    with power(TB[1], ret=DC0):\n"
        "        with wire(Or(X1, X2)): load(R3)\n",
        ["L1", "L2", "L3", "P", "PWS1 / 24vdc", "N1", "PWS1 / 0vdc"],
    ),
    "two blocks that start nothing from one supply": (
        "    with power(L1, L2, L3): load(PWS1)\n"
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X1: load(R1)\n"
        "        with wire(LS2) as X2: load(R2)\n"
        "    with power(DC, ret=DC0):\n"
        "        with wire(Or(X1, X2)): load(R3)\n"
        "    with power(DC, ret=DC0):\n"
        "        with wire(Or(X2, X1)): load(R4)\n",
        ["L1", "L2", "L3", "P", "PWS1 / 24vdc", "N1", "PWS1 / 0vdc", "PWS1 / 0vdc"],
    ),
    "an empty block from a supply": (
        "    with power(L1, L2, L3): load(PWS1)\n"
        "    with power(DC): ...\n"
        "    with power(DC, ret=DC0): load(R1)\n",
        ["L1", "L2", "L3", "PWS1 / 24vdc", "PWS1 / 0vdc"],
    ),
}


def drawn(rows: str, style: Style) -> tuple[BuiltProject, Grid]:
    """Return the build of *rows*, which has no error, and the grid of its sheet."""
    built = ferrule.build(shapes._record(shapes.drawing(rows)))
    assert built.errors == []
    (sheet,) = built.sheets
    found = composed(built, sheet, style)
    assert check(found, built, sheet) == []
    return built, found


def rails(found: Grid) -> list[tuple[int, Glyph]]:
    """Return each name of a rail on *found*, with its index."""
    return [(i, glyph) for i, glyph in enumerate(found.glyphs) if glyph.kind in ("rail", "return")]


@pytest.mark.parametrize(("case", "style"), cross(CASES, WAYS))
def test_a_page_names_only_the_rails_that_a_line_starts_or_ends_at(
    case: tuple[str, list[str]], style: Style
) -> None:
    rows, names = case
    built, found = drawn(rows, style)
    assert sorted(glyph.text for _, glyph in rails(found)) == sorted(names)
    assert page_checks.idle_rails(built, found) == []


@pytest.mark.parametrize(
    ("rows", "count"),
    [
        (CASES["a load"][0], 2),
        (
            "    with power(L1, L2, L3): load(PWS1)\n"
            "    with power(DC, ret=DC0):\n"
            "        with wire(LS1): load(R1)\n",
            5,
        ),
    ],
    ids=["a rail", "a supply"],
)
@pytest.mark.parametrize("way", sorted(WAYS))
def test_each_name_of_a_rail_with_its_line_taken_off_is_reported(
    way: str, rows: str, count: int
) -> None:
    built, found = drawn(rows, WAYS[way])
    names = [glyph for _, glyph in rails(found) if glyph.kind == "rail"]
    assert len(names) == count
    for glyph in names:
        at = glyph.track, glyph.column
        cells = {**found.cells, at: replace(found.cells[at], sides="")}
        (fault,) = page_checks.idle_rails(built, replace(found, cells=cells))
        assert f"the rail {glyph.text!r}" in fault


SOURCES = {
    "a breaker's terminal": ("with wire(CB1): feed(TB[1, 2, 3])", "TB[1, 2, 3]", "L1, L2, L3"),
    "a switched terminal": ("with wire(LS5): feed(TB[1])", "TB[1]", "P"),
}
BODIES = {
    "nothing": " ...\n",
    "a block from another rail": "\n        with power(Q, ret=N2): load(R3)\n",
    "a row that starts at names": "\n        with wire(Or(X1, X2)): load(R3)\n",
}


@pytest.mark.parametrize(("source", "body", "way"), cross(SOURCES, BODIES, WAYS))
def test_a_block_that_starts_nothing_from_a_terminal_of_another_sheet_draws_clean(
    source: tuple[str, str, str], body: str, way: Style
) -> None:
    """The page can draw the symbol of the terminal, and its cells still match the wiring."""
    feeds, start, rail = source
    if "Or" in body and "," in start:
        pytest.skip("a block of three lines holds no row of one line")
    rows = (
        f"    with power({rail}):\n        {feeds}\n"
        'with Sheet("T"):\n'
        "    with power(P, ret=N1):\n"
        "        with wire(LS1) as X1: load(R1)\n"
        "        with wire(LS2) as X2: load(R2)\n"
        f"    with power({start}):{body}"
    )
    if "Or" in body:
        rows = rows.replace(f"power({start})", f"power({start}, ret=N1)")
    shapes.check_grid(shapes.drawing(rows), way)


@pytest.mark.parametrize("way", sorted(WAYS))
def test_the_check_reports_each_rail_whose_name_is_missing_where_a_line_ends(way: str) -> None:
    built, found = drawn(CASES["a load"][0], WAYS[way])
    for index, glyph in rails(found):
        assert check(without(found, index), built, built.sheets[0]) != [], glyph.text
