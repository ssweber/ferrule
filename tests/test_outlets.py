"""The outputs at the symbol of a device with no figure, such as X1 and X2 of a transformer.

The symbol says where the rows from each output are, and the names on those
sheets say where the symbol is (`ferrule.grid.outlets`). Each case draws in
every style, and its pages pass the checks of `page_checks`.
"""

from __future__ import annotations

import page_checks
import pytest
import test_shapes as shapes
from stamps import sheet_faults
from test_grid import flaws
from ways import WAYS

import ferrule
from ferrule import xref
from ferrule.grid import nets
from ferrule.grid.cells import Glyph
from ferrule.grid.layers import AtSlot
from ferrule.grid.page import Package, Page, package
from ferrule.grid.sheet import composed
from ferrule.style import Style

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Source, Transform


class Tapped(Device):
    primary = Transform("H1", "H2", symbol="transformer", default=True)
    x1, x2, x3 = Source("X1"), Source("X2"), Source("X3")


class Twin(Device):
    primary = Transform("H1", "H2", symbol="transformer", default=True)
    x1, x2, y1, y2 = Source("X1"), Source("X2"), Source("Y1"), Source("Y2")


class Supply(Device):
    line = Transform("L", Return("N"), default=True)
    plus, minus = Source("+"), Source("-")


class Dual(Device):
    a = Transform("H1", "H2", symbol="transformer", default=True)
    b = Transform("H3", "H4", symbol="transformer")
    x1, x2 = Source("X1"), Source("X2")


L1, L2 = Rail.supply("L1", "L2", volts="480vac")
HOT, N = Rail.supply("HOT", neutral="N", volts="120vac")
with Location("Panel"):
    T1 = DEVICE
    LT1, LT2, LT3 = PilotLight("LT1"), PilotLight("LT2"), PilotLight("LT3")
"""
ONE = 'Transformer("T1", primary="480vac", secondary="120vac")'
DRAWN = 'with Sheet("A"):\n    with power(L1, L2): load(T1)\n'


def pages(device: str, rows: str, style: Style) -> Package:
    """Return the pages of a drawing where T1 is *device*, after each check of its sheets and pages."""
    built = ferrule.build(shapes._record(HEAD.replace("DEVICE", device) + rows))
    grids = {sheet.number: composed(built, sheet, style) for sheet in built.sheets}
    for sheet in built.sheets:
        assert nets.check(grids[sheet.number], built, sheet) == []
        assert flaws(grids[sheet.number], built, sheet) == []
    assert sheet_faults(built, grids) == []
    found = package(built, style)
    assert found.findings == ()
    assert page_checks.package_faults(built, found, style) == []
    return found


def printed(page: Page, index: int) -> str:
    """Return the reference that glyph *index* of *page* prints, or nothing."""
    return " ".join(
        entry.text
        for entry in page.placed.entries
        if entry.layer == "references" and entry.at == AtSlot(index, "refs")
    )


def place(page: Page, index: int, style: Style) -> str:
    """Return the reference to the place where the line of glyph *index* of *page* ends."""
    pin = page.placed.glyphs[index].pins[0]
    return xref.cite(xref.Spot(page.label, pin.x, pin.y), style)


def ends(page: Page) -> list[tuple[int, Glyph]]:
    """Return each glyph of *page* with an end of an output's line, with its index."""
    return [(i, g) for i, g in enumerate(page.placed.grid.glyphs) if g.outlet is not None]


def names(page: Page) -> list[tuple[str, str]]:
    """Return the kind and the text of each name past the right rail of *page*, from the top track down."""
    grid = page.placed.grid
    found = [g for g in grid.glyphs if g.column > grid.rail and g.kind in ("arrow", "point")]
    return [(g.kind, g.text) for g in sorted(found, key=lambda g: g.track)]


def assert_cited(found: Package, style: Style) -> None:
    """Assert that the arrow of each output cites every place of the output on the other sheets, and that each cites it."""
    arrows = [(p, i, g) for p in found.pages for i, g in ends(p) if g.kind == "arrow"]
    others = [(p, i, g) for p in found.pages for i, g in ends(p) if g.kind != "arrow"]
    assert arrows
    assert {g.outlet for _, _, g in others} == {g.outlet for _, _, g in arrows}
    for page, index, glyph in arrows:
        far = [place(p, i, style) for p, i, g in others if g.outlet == glyph.outlet]
        assert printed(page, index).split() == list(dict.fromkeys(far)), glyph.text
        for p, i, g in others:
            if g.outlet == glyph.outlet:
                assert printed(p, i) == place(page, index, style), g.text


CASES = {
    "a rail from each output": (
        ONE,
        'A, B = T1.x1("120V"), T1.x2("0V")\n'
        + DRAWN
        + 'with Sheet("B"):\n    with power(A, ret=B): load(LT1)\n'
        + 'with Sheet("C"):\n    with power(A, ret=B): load(LT2)\n',
        ["120V", "0V"],
    ),
    "a block from an output with no name": (
        ONE,
        DRAWN + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT1)\n',
        ["1", "2"],
    ),
    "a center tap": (
        'Tapped("T1")',
        DRAWN
        + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT1)\n'
        + '    with power(T1["X3"], ret=T1["X2"]): load(LT2)\n',
        ["1", "3", "2"],
    ),
    "two secondaries": (
        'Twin("T1")',
        DRAWN
        + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT1)\n'
        + 'with Sheet("C"):\n    with power(T1["Y1"], ret=T1["Y2"]): load(LT2)\n',
        ["1", "3", "2", "4"],
    ),
    "a supply between two loads of one block": (
        'Supply("T1")',
        'with Sheet("A"):\n    with power(HOT, ret=N):\n'
        + "        load(LT2)\n        load(T1)\n        load(LT3)\n"
        + 'with Sheet("B"):\n    with power(T1["+"], ret=T1["-"]): load(LT1)\n',
        ["1", "2"],
    ),
    "two primaries": (
        'Dual("T1")',
        'with Sheet("A"):\n    with power(L1, L2): load(T1.a)\n'
        + 'with Sheet("B"):\n    with power(L1, L2): load(T1.b)\n'
        + 'with Sheet("C"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT1)\n',
        ["1", "2"],
    ),
}


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize(("device", "rows", "texts"), CASES.values(), ids=CASES)
def test_an_output_and_its_rows_on_other_sheets_cite_each_other(
    device: str, rows: str, texts: list[str], style: Style
) -> None:
    found = pages(device, rows, style)
    first, *others = found.pages
    assert names(first) == [("arrow", text) for text in texts]
    # A second primary draws no output, because the build doesn't say which outputs it feeds.
    assert all(names(page) == [] for page in others)
    assert_cited(found, style)


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_an_output_whose_rows_come_before_its_symbol_is_cited_too(style: Style) -> None:
    rows = 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT1)\n' + DRAWN
    found = pages(ONE, rows, style)
    assert names(found.pages[1]) == [("arrow", "1"), ("arrow", "2")]
    assert_cited(found, style)


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_an_output_that_only_its_own_sheet_uses_has_a_plain_name(style: Style) -> None:
    rows = DRAWN + '    with power(T1["X1"], ret=T1["X2"]): load(LT1)\n'
    (page,) = pages(ONE, rows, style).pages
    assert names(page) == [("point", "1"), ("point", "2")]
    assert ends(page) == []


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_an_output_with_a_name_that_no_row_starts_from_has_the_name(style: Style) -> None:
    rows = DRAWN + '    with power(T1.x1("24h"), T1.x2("24n")): ...\n'
    (page,) = pages(ONE, rows, style).pages
    assert names(page) == [("point", "24h"), ("point", "24n")]


@pytest.mark.parametrize("spare", ['T1.spare("X2")\n', ""], ids=["spare", "not used"])
@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_an_output_with_no_wire_keeps_its_lead_and_has_no_name(spare: str, style: Style) -> None:
    rows = spare + DRAWN + 'with Sheet("B"):\n    with power(T1["X1"], ret=N): load(LT1)\n'
    found = pages(ONE, rows, style)
    first = found.pages[0].placed
    assert names(found.pages[0]) == [("arrow", "1")]
    (index,) = [i for i, g in enumerate(first.grid.glyphs) if g.device == "T1"]
    assert first.glyphs[index].pin("out", 1) is not None
    slots = [e for e in first.entries if e.layer == "pins" and isinstance(e.at, AtSlot)]
    pins = {e.text for e in slots if isinstance(e.at, AtSlot) and e.at.glyph == index}
    assert pins == {"H1", "H2", "X1", "X2"}
    assert_cited(found, style)
