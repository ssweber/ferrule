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
from ferrule.grid.nets import check, check_pages
from ferrule.grid.page import package
from ferrule.grid.sheet import composed
from ferrule.ids import PinId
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
    "a terminal on a rail": ("feed(TB[1])", "TB[1]", "P"),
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
        f"    with power({rail}): load({'MTR1' if ',' in rail else 'R4'})\n"
        f"    with power({start}):{body}"
    )
    if "Or" in body:
        rows = rows.replace(f"power({start})", f"power({start}, ret=N1)")
    shapes.check_grid(shapes.drawing(rows), way)


@pytest.mark.parametrize(
    ("body", "inner", "way"),
    cross(
        {"no row": "", "a row that starts at names": "        with wire(Or(X1, X2)): load(R3)\n"},
        {
            "a block from another rail": "            with power(Q, ret=N2): load(R4)\n",
            "a row that starts at names": "            with wire(Or(X1, X2)): load(R5)\n",
        },
        WAYS,
    ),
)
def test_a_rail_that_nothing_starts_at_goes_around_a_block_from_its_terminal(
    body: str, inner: str, way: Style
) -> None:
    """No row on the sheet starts at P, so the page has no name of it, and the cells still match."""
    rows = (
        "    with power(P): feed(TB[1])\n"
        'with Sheet("T"):\n'
        "    with power(Q, ret=N2):\n"
        "        with wire(LS1) as X1: load(R1)\n"
        "        with wire(LS2) as X2: load(R2)\n"
        f"    with power(P, ret=N1):\n{body}"
        f"        with power(TB[1], ret=N1):\n{inner}"
    )
    shapes.check_grid(shapes.drawing(rows), way)


@pytest.mark.parametrize("way", sorted(WAYS))
def test_the_check_reports_each_rail_whose_name_is_missing_where_a_line_ends(way: str) -> None:
    built, found = drawn(CASES["a load"][0], WAYS[way])
    for index, glyph in rails(found):
        assert check(without(found, index), built, built.sheets[0]) != [], glyph.text


# A drive whose output names its three lines, issue 366.
DRIVE = """\
from ferrule import *
from ferrule.hardware.generic import *

PE = Rail.earth("PE")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
with Location("Main"):
    D1 = Drive("D1", volts_in="480vac", volts_out="480vac").pin(Earth, PE)
with Location("Field"):
    M1 = Motor("M1", hp=5, volts="480vac").pin(Earth, PE)
    M2 = Motor("M2", hp=5, volts="480vac").pin(Earth, PE)
OUT = D1.output("U,V,W")
with Sheet("Power"):
    with power(L1, L2, L3): load(D1)
"""
LINES = ["L1", "L2", "L3"]
OUTPUT = ["D1 / U", "D1 / V", "D1 / W"]
# Each case is the rows after the row of the drive, and the name of each rail on the page.
OUTPUTS: dict[str, tuple[str, list[str]]] = {
    "two loads": ("    with power(OUT):\n        load(M1)\n        load(M2)\n", LINES + OUTPUT),
    "two blocks": (
        "    with power(OUT): load(M1)\n    with power(OUT): load(M2)\n",
        LINES + OUTPUT + OUTPUT,
    ),
    "a second block that writes no name": (
        "    with power(OUT): load(M1)\n    with power(D1.output): load(M2)\n",
        LINES + OUTPUT + OUTPUT,
    ),
    "a block in a block": (
        "    with power(OUT):\n        load(M1)\n        with power(OUT): load(M2)\n",
        LINES + OUTPUT,
    ),
    "a block on another sheet": (
        '    with power(OUT): load(M1)\nwith Sheet("Two"):\n    with power(OUT): load(M2)\n',
        LINES + OUTPUT + OUTPUT,
    ),
}


@pytest.mark.parametrize(("case", "style"), cross(OUTPUTS, WAYS))
def test_each_line_of_a_named_drive_output_starts_at_its_own_name(
    case: tuple[str, list[str]], style: Style
) -> None:
    rows, names = case
    built = ferrule.build(shapes._record(DRIVE + rows))
    assert built.errors == []
    found = [composed(built, sheet, style) for sheet in built.sheets]
    assert sorted(glyph.text for each in found for _, glyph in rails(each)) == sorted(names)
    shapes.check_grid(DRIVE + rows, style)


def test_a_drive_output_with_one_empty_name_still_draws() -> None:
    """The build reports the empty name. Each named line starts at its name, and D1 draws V/T2."""
    text = (
        DRIVE.replace("U,V,W", "U,,W")
        + "    with power(OUT):\n        load(M1)\n        load(M2)\n"
    )
    built = ferrule.build(shapes._record(text))
    assert [f.code for f in built.errors] == ["label-empty"]
    (sheet,) = built.sheets
    names = [glyph.text for _, glyph in rails(composed(built, sheet, WAYS["us"]))]
    assert names == [*LINES, "D1 / U", "D1 / W"]
    shapes.check_grid(text)


# A block from LS11:14 that holds only another block, issue 402. The field is the rows from LS11 on.
NO_ROW = """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS3 = LimitSwitch("LS3")
    LS11 = LimitSwitch("LS11")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS3) as X1: load(R1)
    with power(P, ret=N1):
        load(R2)
%s"""
NO_ROWS = {
    "the drawing of issue 402": (
        "        with wire(LS11, Or(X1, X1)):\n"
        '            with power(LS11["14"]):\n'
        "                with power(L1, L2, L3): load(MTR1)\n"
    ),
    "a name in the row and no Or": (
        "        with wire(LS11, X1):\n"
        '            with power(LS11["14"]):\n'
        "                with power(L1, L2, L3): load(MTR1)\n"
    ),
    "no name in the row": (
        "        with wire(LS11):\n"
        '            with power(LS11["14"]):\n'
        "                with power(L1, L2, L3): load(MTR1)\n"
    ),
    "a block in a block in the block": (
        "        with wire(LS11):\n"
        '            with power(LS11["14"]):\n'
        "                with power(P):\n"
        "                    with power(L1, L2, L3): load(MTR1)\n"
    ),
}


@pytest.mark.parametrize(("rows", "style"), cross(NO_ROWS, WAYS))
def test_a_block_with_no_row_of_its_own_draws_no_line(rows: str, style: Style) -> None:
    built = ferrule.build(shapes._record(NO_ROW % rows))
    assert "unconnected-pin" in {f.code for f in built.errors}
    (sheet,) = built.sheets
    found = composed(built, sheet, style)
    assert check(found, built, sheet) == []
    (left,) = [
        cell
        for cell in found.cells.values()
        if cell.e is not None and cell.e.pin == PinId("LS11", "14")
    ]
    assert "E" not in left.sides
    pages = [page.placed.grid for page in package(built, style).pages if page.number == 2]
    assert check_pages(pages, built, sheet) == []
