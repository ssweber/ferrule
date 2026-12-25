"""The outputs at the symbol of a device with no figure, such as X1 and X2 of a transformer.

The symbol says where the rows from each output are, and the names on those
sheets say where the symbol is (`ferrule.grid.outlets`). Each case draws in
every style, and its pages pass the checks of `page_checks`.
"""

from __future__ import annotations

from dataclasses import replace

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
from ferrule.ids import PinId
from ferrule.style import Style

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load, Source, Transform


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


class Pair(Device):
    primary = Transform("H1", "H2", symbol="transformer", default=True)
    secondary = Source("X1", "X2")


class Three(Device):
    load = Load("A", "B", "C", default=True)


PE = Rail.earth("PE")
L1, L2 = Rail.supply("L1", "L2", volts="480vac")
HOT, N = Rail.supply("HOT", neutral="N", volts="120vac")
with Location("Panel"):
    T1 = DEVICE
    LT1, LT2, LT3 = PilotLight("LT1"), PilotLight("LT2"), PilotLight("LT3")
    T2 = Transformer("T2", primary="120vac", secondary="24vac")
    FU1, S1 = Fuse("FU1", poles=2, amps=1), Pushbutton("S1", contacts="NO")
    PX1, M1 = Sensor("PX1"), Three("M1")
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
    """Return each glyph of *page* with an end of an output's line, with its index, from the top track down."""
    found = [(i, g) for i, g in enumerate(page.placed.grid.glyphs) if g.outlets]
    return sorted(found, key=lambda each: (each[1].track, each[1].column))


def names(page: Page) -> list[tuple[str, str]]:
    """Return the kind and the text of each name past the right rail of *page*, from the top track down."""
    grid = page.placed.grid
    found = [g for g in grid.glyphs if g.column > grid.rail and g.kind in ("arrow", "point")]
    return [(g.kind, g.text) for g in sorted(found, key=lambda g: g.track)]


def assert_cited(found: Package, style: Style) -> None:
    """Assert that the arrow of each output cites every place of the output on the other sheets, and that each cites it.

    So no arrow is without a reference, and a name that stands for two outputs cites two arrows.
    """
    arrows = [(p, i, g) for p in found.pages for i, g in ends(p) if g.kind == "arrow"]
    others = [(p, i, g) for p in found.pages for i, g in ends(p) if g.kind != "arrow"]
    assert arrows
    assert {o for _, _, g in others for o in g.outlets} == {
        o for *_, g in arrows for o in g.outlets
    }
    for these, those in ((arrows, others), (others, arrows)):
        for page, index, glyph in these:
            far = [place(p, i, style) for p, i, g in those if set(g.outlets) & set(glyph.outlets)]
            assert far
            assert printed(page, index).split() == list(dict.fromkeys(far)), glyph.text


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


BLOCK = 'with Sheet("B"):\n    with power(T1["X1", "X2"]): load(T2)\n'
LAST = 'with Sheet("C"):\n    with power(T2["X1"], ret=T2["X2"]): load(LT1)\n'
OWN = '    with power(T1["X1"], ret=T1["X2"]): load(LT1)\n'
THIRD = 'T3 = Transformer("T3", primary="480vac", secondary="120vac")'

CITED = {
    "two transformers in series": (ONE, DRAWN + BLOCK + LAST),
    "a fuse of two poles after two outputs": (
        ONE,
        DRAWN + BLOCK.replace("]):", "]), wire(FU1):") + LAST,
    ),
    "a part with two outputs": (
        'Pair("T1")',
        DRAWN + BLOCK.replace('T1["X1", "X2"]', "T1.secondary") + LAST,
    ),
    "a part with two outputs and an output beside it": (
        f'Pair("T1")\n    {THIRD}',
        DRAWN
        + "    with power(L1, L2): load(T3)\n"
        + 'with Sheet("B"):\n    with power(T1.secondary, T3["X1"]): load(M1)\n',
    ),
    "two blocks from two outputs": (
        ONE,
        DRAWN + BLOCK + '    with power(T1["X1", "X2"]), wire(FU1): load(M1["A", "B"])\n' + LAST,
    ),
    "a sheet that returns to an output and starts from both": (
        ONE,
        DRAWN
        + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT2)\n'
        + '    with power(T1["X1", "X2"]): load(T2)\n'
        + LAST,
    ),
    "its own sheet and another one": (
        ONE,
        DRAWN + OWN + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT2)\n',
    ),
    "its own sheet returns to it, and another one uses it": (
        ONE,
        DRAWN
        + '    with power(HOT, ret=T1["X2"]): load(LT1)\n'
        + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT2)\n',
    ),
    "a second primary near the block": (
        'Dual("T1")',
        'with Sheet("A"):\n    with power(L1, L2): load(T1.a)\n'
        + 'with Sheet("B"):\n    with power(L1, L2): load(T1.b)\n'
        + OWN,
    ),
    "the Return pin of a load": (
        ONE,
        'LT1.pin(Return, T1["X2"])\n'
        + DRAWN
        + 'with Sheet("B"):\n    with power(T1["X1"]): load(LT1)\n',
    ),
    "a contact after the Return pin of a load": (
        ONE,
        'LT1.pin(Return, And(S1, T1["X2"]))\n'
        + DRAWN
        + 'with Sheet("B"):\n    with power(T1["X1"]): load(LT1)\n',
    ),
}


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize(("device", "rows"), CITED.values(), ids=CITED)
def test_every_name_of_an_output_on_another_sheet_is_cited(
    device: str, rows: str, style: Style
) -> None:
    found = pages(device, rows, style)
    assert [kind for kind, _ in names(found.pages[0])][:2] == ["arrow", "arrow"]
    assert_cited(found, style)


PLAIN = {
    "a block that feeds nothing": (
        ONE,
        DRAWN + OWN + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): ...\n',
        [("point", "1"), ("point", "2")],
    ),
    "a return that no load of the sheet uses": (
        ONE,
        "LT2.pin(Return, N)\n"
        + DRAWN
        + OWN
        + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT2)\n',
        [("arrow", "1"), ("point", "2")],
    ),
    "a return that only a sensor of the sheet uses": (
        ONE,
        "LT1.pin(Return, N)\n"
        + DRAWN
        + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]), wire(PX1): load(LT1)\n',
        [("arrow", "1"), ("point", "3")],
    ),
    "the Return pin of a sensor": (
        ONE,
        'PX1.pin(Return, T1["X2"])\nLT1.pin(Return, N)\n'
        + DRAWN
        + 'with Sheet("B"):\n    with power(T1["X1"]), wire(PX1): load(LT1)\n',
        [("arrow", "1"), ("point", "3")],
    ),
}


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize(("device", "rows", "said"), PLAIN.values(), ids=PLAIN)
def test_an_output_that_no_name_of_another_sheet_can_cite_has_no_arrow(
    device: str, rows: str, said: list[tuple[str, str]], style: Style
) -> None:
    found = pages(device, rows, style)
    assert names(found.pages[0]) == said
    for page in found.pages:
        assert all(printed(page, index) for index, _ in ends(page))


@pytest.mark.parametrize("lost", ["", 'LT9 = PilotLight("LT9")\n'], ids=["clean", "error"])
@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_a_grounded_output_that_a_load_draws_has_one_warning_for_its_ground(
    lost: str, style: Style
) -> None:
    text = (
        "from ferrule import *\nfrom ferrule.hardware.generic import *\n"
        'L1, L2 = Rail.supply("L1", "L2", volts="480vac")\nPE = Rail.earth("PE")\n' + lost
    )
    text += f'with Location("Panel"):\n    T1, LT1 = {ONE}, PilotLight("LT1")\n'
    text += 'T1.pin("X2", PE)\n' + DRAWN
    text += 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT1)\n'
    built = ferrule.build(shapes._record(text))
    assert bool(built.errors) == bool(lost)
    (warning,) = package(built, style).findings
    assert warning.code == "earth-not-drawn"
    assert "no sheet draws the wire from T1:X2 to PE" in warning.problem


@pytest.mark.parametrize("at", [0, 2], ids=["the arrow", "the name on the other sheet"])
def test_the_page_check_reports_a_lost_output_beside_an_arrow_of_the_same_point(at: int) -> None:
    """The arrow of the name FEED has the point of X1 too, so a check of the points finds no fault."""
    device = ONE + '\n    TB = Strip("TB", "1..4")'
    rows = (
        DRAWN
        + '    with power(T1["X1"], ret=T1["X2"]):\n        with wire(TB[1]) as FEED: load(LT1)\n'
    )
    rows += 'with Sheet("B"):\n    with power(FEED, ret=T1["X2"]): load(LT2)\n'
    rows += 'with Sheet("C"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT3)\n'
    built = ferrule.build(shapes._record(HEAD.replace("DEVICE", device) + rows))
    sheet = built.sheets[at]
    grid = composed(built, sheet)
    assert nets.check(grid, built, sheet) == []
    x1 = PinId("T1", "X1")
    glyphs = tuple(replace(g, outlets=()) if x1 in g.outlets else g for g in grid.glyphs)
    assert glyphs != grid.glyphs
    (fault,) = nets.check(replace(grid, glyphs=glyphs), built, sheet)
    assert (fault.kind, fault.ends) == ("undrawn", (x1,))
