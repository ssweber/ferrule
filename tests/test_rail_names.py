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
from test_grid import lost_lines, without
from ways import WAYS

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.cells import Glyph, Grid
from ferrule.grid.nets import check, check_pages, stretches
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


# A supply whose two outputs have names, and blocks that start at both outputs together. The
# field is the rows after the row of the relay.
OUTPUTS_BY_PIN = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load

class Heater(Device):
    element = Load("A1", "A2", symbol="coil", default=True)

L, N = Rail.supply("L", "N", volts="120vac")
PE = Rail.earth("PE")
with Location("Main"):
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
    CB1 = Breaker("CB1", poles=2)
    R1 = ControlRelay("R1").spare("contact")
    HTR1 = Heater("HTR1")
    HTR2 = Heater("HTR2")
DC, DC0 = PS1.pos("24vdc"), PS1.neg("0vdc")
with Sheet("S"):
    with power(L, ret=N): load(PS1)
    with power(DC, ret=DC0): load(R1)
"""
BOTH = '    with power(PS1["+", "-"])'
BY_PIN = {
    "a block from the parts": (
        "    with power(PS1.pos, PS1.neg), wire(CB1):\n        load(HTR1)\n        load(HTR2)\n",
        1,
    ),
    "one block": (f"{BOTH}, wire(CB1):\n        load(HTR1)\n        load(HTR2)\n", 1),
    "two blocks": (f"{BOTH}, wire(CB1): load(HTR1)\n{BOTH}: load(HTR2)\n", 2),
    "a block in a block": (
        f"{BOTH}:\n        with wire(CB1): load(HTR1)\n    {BOTH}: load(HTR2)\n",
        1,
    ),
    "a block on another sheet": (
        f'{BOTH}, wire(CB1): load(HTR1)\nwith Sheet("Two"):\n{BOTH}: load(HTR2)\n',
        2,
    ),
}


@pytest.mark.parametrize(("case", "style"), cross(BY_PIN, WAYS))
def test_a_block_from_the_pins_of_a_supply_starts_at_the_names_of_its_outputs(
    case: tuple[str, int], style: Style
) -> None:
    """Point 1 of issue 456: the page drew the supply again, and its texts stood on each other."""
    rows, blocks = case
    text = OUTPUTS_BY_PIN + rows
    built = ferrule.build(shapes._record(text))
    assert built.errors == []
    found = [composed(built, sheet, style) for sheet in built.sheets]
    names = [g.text for each in found for _, g in rails(each) if g.kind == "rail"]
    assert names.count("PS1 / 24vdc") == 1 + blocks
    assert not [g for each in found for g in each.glyphs if g.kind == "source"]
    shapes.check_grid(text, style)


NAMED = 'DC, DC0 = PS1.pos("24vdc"), PS1.neg("0vdc")\n'
RELAY = '    R1 = ControlRelay("R1").spare("contact")\n'
RELAY_ROW = "    with power(DC, ret=DC0): load(R1)\n"
# Each case is the line that names outputs of the supply, the row of the relay, and the names that
# the pages print over the lines from "+" and from "-".
NO_RAIL = {
    "outputs with no name": ("", "", ("PS1 / 1", "PS1 / 2")),
    "names that no row uses": (NAMED, "", ("PS1 / 1", "PS1 / 2")),
    "a name on + only": (
        'DC = PS1.pos("24vdc")\n',
        '    with power(DC, ret=PS1["-"]): load(R1)\n',
        ("PS1 / 24vdc", "PS1 / 1"),
    ),
}


@pytest.mark.parametrize(("case", "rows", "style"), cross(NO_RAIL, BY_PIN, WAYS))
def test_each_output_of_a_block_starts_at_a_name_when_no_rail_is_on_it(
    case: tuple[str, str, tuple[str, str]], rows: tuple[str, int], style: Style
) -> None:
    """Point 2 of issue 473: the page drew the supply twice, and its texts stood on each other."""
    named, relay, names = case
    text = OUTPUTS_BY_PIN.replace(NAMED, named).replace(RELAY_ROW, relay) + rows[0]
    text = text if relay else text.replace(RELAY, "")
    built = ferrule.build(shapes._record(text))
    assert built.errors == []
    found = [composed(built, sheet, style) for sheet in built.sheets]
    printed = [g.text for each in found for _, g in rails(each) if g.kind == "rail"]
    for name in names:
        assert printed.count(name) == rows[1] + bool(relay)
    assert not [g for each in found for g in each.glyphs if g.kind == "source"]
    assert [f.concise() for f in package(built, style).findings if f.level != "info"] == []
    shapes.check_grid(text, style)


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize("earth", ["", '.pin("X2", PE)'], ids=["no earth", "an earth"])
def test_a_block_from_the_pins_of_a_transformer_prints_the_names_of_the_pins(
    earth: str, style: Style
) -> None:
    """A transformer has no figure, so no other place on the pages says which number is X1."""
    supply = 'PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)'
    assert supply in OUTPUTS_BY_PIN
    text = OUTPUTS_BY_PIN.replace(
        supply, f'T1 = Transformer("T1", primary="120vac", secondary="24vac"){earth}'
    )
    for old in (NAMED, RELAY, RELAY_ROW):
        text = text.replace(old, "")
    text = text.replace("power(L, ret=N): load(PS1)", "power(L, N): load(T1)")
    text = text.replace('    CB1 = Breaker("CB1", poles=2)\n', "")
    text += '    with power(T1["X1", "X2"]):\n        load(HTR1)\n        load(HTR2)\n'
    built = ferrule.build(shapes._record(text))
    assert built.errors == []
    found = package(built, style)
    glyphs = [g for page in found.pages for g in page.placed.grid.glyphs if g.kind == "source"]
    assert [pin for g in glyphs for line in g.pins for pin in line if pin] == ["X1", "X2"]
    told = [f.code for f in found.findings if f.level == "warning"]
    assert told == ["earth-not-drawn"] * bool(earth)


# Each case is a drawing whose second block starts at pins on the line side of a device, and the
# pairs of pins that a line joins. The pins are on rails, and they are no output of a supply.
SCREWS = {
    "breakers": (
        shapes.drawing(
            "    with power(L1, L2, L3):\n"
            "        with wire(CB1): load(MTR1)\n"
            '    with power(CB1["1", "3", "5"]), wire(CB2): load(MTR2)\n'
        ),
        {("CB1:1", "CB2:1"), ("CB1:3", "CB2:3"), ("CB1:5", "CB2:5")},
    ),
    "a reversing pair": (
        shapes.RAILS
        + """\
with Location("Main"):
    I1 = MechInterlock("I1")
    C1 = Contactor("C1").mount(I1).spare("A1", "A2")
    C2 = Contactor("C2").mount(I1).spare("A1", "A2")
    OL1 = Overload("OL1").spare("trip")
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(C1): feed(OL1.poles)
    with power(C1["5L3", "3L2", "1L1"]):
        with wire(C2): feed(OL1.poles)
    with power(OL1.poles): load(MTR1)
""",
        {("C1:5L3", "C2:1L1"), ("C1:3L2", "C2:3L2"), ("C1:1L1", "C2:5L3")},
    ),
}


@pytest.mark.parametrize(("case", "style"), cross(SCREWS, WAYS))
def test_a_block_from_the_line_side_of_a_device_runs_from_the_cells_of_its_pins(
    case: tuple[str, set[tuple[str, str]]], style: Style
) -> None:
    text, pairs = case
    built = ferrule.build(shapes._record(text))
    assert built.errors == []
    (sheet,) = [sheet for sheet in built.sheets if sheet.blocks]
    found = composed(built, sheet, style)
    lines = [{str(port.pin) for port in line.ends.values()} for line in stretches([found])]
    for start, end in pairs:
        assert any({start, end} <= line for line in lines), (start, end)
    # No block starts at a name of the device, such as "CB1 / L1".
    device = min(pairs)[0].partition(":")[0]
    assert not [g.text for _, g in rails(found) if g.text.startswith(device)]
    shapes.check_grid(text, style)


# Each case is the rows after the first block. X1 is the name of a row of that block, issue 456.
NO_LINE = {
    "a block from other rails": (
        "    with power(X1, ret=N1): load(R2)\n"
        "    with power(X1):\n"
        "        with power(L1, L2, L3): load(MTR1)\n",
        1,
    ),
    "the only block from the name": (
        "    with power(X1):\n        with power(L1, L2, L3): load(MTR1)\n",
        0,
    ),
    "an empty block": ("    with power(X1): ...\n    with power(X1, ret=N1): load(R2)\n", 1),
    "a row that starts at other names": (
        "    with power(P, ret=N1):\n"
        "        with wire(LS2) as X2: load(R2)\n"
        "        with wire(LS3) as X3: load(R3)\n"
        "    with power(X1, ret=N1):\n        with wire(Or(X2, X3)): load(R4)\n",
        0,
    ),
    "a block from the same name": (
        "    with power(X1, ret=N1):\n        with power(X1, ret=N1): load(R2)\n",
        1,
    ),
}


@pytest.mark.parametrize(("case", "style"), cross(NO_LINE, WAYS))
def test_a_page_leaves_out_an_as_name_that_starts_no_line(
    case: tuple[str, int], style: Style
) -> None:
    rows, count = case
    head = "    with power(P, ret=N1):\n        with wire(LS1) as X1: load(R1)\n"
    built, found = drawn(head + rows, style)
    starts = [
        g
        for g in found.glyphs
        if g.kind == "point" and g.text == "X1" and found.tracks[g.track].kind == "head"
    ]
    assert len(starts) == count
    assert page_checks.idle_rails(built, found) == []
    shapes.check_grid(shapes.drawing(head + rows), style)


def test_the_check_reports_the_lost_line_of_a_name_whose_other_block_starts_nothing() -> None:
    head = "    with power(P, ret=N1):\n        with wire(LS1) as X1: load(R1)\n"
    other = "    with power(X1):\n        with power(L1, L2, L3): load(MTR1)\n"
    # On another sheet the name is an arrow.
    for rows in (other, 'with Sheet("Two"):\n' + other):
        assert lost_lines(ferrule.build(shapes._record(shapes.drawing(head + rows)))) == []
