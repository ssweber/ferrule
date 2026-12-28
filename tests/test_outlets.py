"""The outputs at the symbol of a device with no figure, such as X1 and X2 of a transformer.

The symbol says where the rows from each output are, and the names on those
sheets say where the symbol is (`ferrule.grid.outlets`). Each case draws in
every style, and its pages pass the checks of `page_checks`.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace

import page_checks
import pytest
import test_shapes as shapes
from crossed import cross
from stamps import sheet_faults
from test_grid import flaws
from ways import WAYS

import ferrule
from ferrule import xref
from ferrule.built import BuiltProject, BuiltSheet, source_pins
from ferrule.grid import nets
from ferrule.grid.cells import Glyph, Grid, cells_of, goes_out
from ferrule.grid.grounds import on_their_lines
from ferrule.grid.layers import AtSlot
from ferrule.grid.mismatch import mismatches
from ferrule.grid.page import Package, Page, package
from ferrule.grid.sheet import composed
from ferrule.grid.started import started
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


class Boxed(Transformer):
    drawn_as = "block"


class BoxedTapped(Tapped):
    drawn_as = "block"


class Two(Device):
    load = Load("A", "B", default=True)


class Three(Device):
    load = Load("A", "B", "C", default=True)


L1, L2 = Rail.supply("L1", "L2", volts="480vac")
"""
RAILS = {
    "PE": 'PE = Rail.earth("PE")',
    "HOT": 'HOT, N = Rail.supply("HOT", neutral="N", volts="120vac")',
}
DEVICES = {
    "T2": 'Transformer("T2", primary="120vac", secondary="24vac")',
    "T3": 'Transformer("T3", primary="480vac", secondary="120vac")',
    "FU1": 'Fuse("FU1", poles=2, amps=1)',
    "S1": 'Pushbutton("S1", contacts="NO")',
    "PX1": 'Sensor("PX1")',
    "PS1": 'PowerSupply("PS1")',
    "M1": 'Three("M1")',
    "M2": 'Two("M2")',
    "TB": 'Strip("TB", T=Terminals(2))',
    "TC": 'Strip("TC", A=Bank(4), B=Bank(4))',
} | {f"LT{n}": f'PilotLight("LT{n}")' for n in range(1, 101)}
ONE = 'Transformer("T1", primary="480vac", secondary="120vac")'
X1, X2 = PinId("T1", "X1"), PinId("T1", "X2")
DRAWN = 'with Sheet("A"):\n    with power(L1, L2): load(T1)\n'


def drawing(device: str, rows: str) -> str:
    """Return a drawing file with *rows*, where T1 is *device*, that declares only what *rows* use."""
    used = set(re.findall(r"\w+", rows))
    if "N" in used:
        used.add("HOT")
    rails = [line for name, line in RAILS.items() if name in used]
    devices = [f"    {name} = {made}" for name, made in DEVICES.items() if name in used]
    return HEAD + "\n".join(
        [*rails, 'with Location("Panel"):', f"    T1 = {device}", *devices, rows]
    )


def build(text: str, *errors: str) -> BuiltProject:
    """Return the build of *text*, whose errors are *errors*."""
    built = ferrule.build(shapes._record(text))
    assert [f.code for f in built.errors] == [*errors]
    return built


def assert_on_the_lines(built: BuiltProject, sheet: BuiltSheet, grid: Grid) -> None:
    """Assert that the line of each output at a load of *sheet* carries the wires that leave there.

    These are the wires of the output that the sheet doesn't draw whole. Any
    other wire on the line ends at the output too.
    """
    built = on_their_lines(started(built))
    outputs = source_pins(built)
    points = {wire.point for wire in built.wires}
    for glyph in (each for each in grid.glyphs if each.kind == "end"):
        for track, column in cells_of(glyph):
            port = grid.cells[track, column].e
            if port is None or port.pin not in outputs or port.point not in points:
                continue
            here = [
                w for w in built.wires if port.pin in (w.start, w.end) and w.point == port.point
            ]
            while (link := grid.link((track, column), "E")) is not None:
                on = {*link.wires}
                assert {w.id for w in here if sheet.number not in w.sheets} <= on
                assert on <= {w.id for w in here}
                column += 1
            assert grid.cells[track, column].token in ("name", "arrow")


def pages(device: str, rows: str, style: Style, *errors: str) -> Package:
    """Return the pages of a drawing where T1 is *device*, after each check of its sheets and pages.

    The pages have no finding. A build with an error gets no `page-mismatch`
    warning, so `nets.check()` looks at each sheet too.
    """
    built = build(drawing(device, rows), *errors)
    grids = {sheet.number: composed(built, sheet, style) for sheet in built.sheets}
    for sheet in built.sheets:
        assert nets.check(grids[sheet.number], built, sheet) == []
        assert flaws(grids[sheet.number], built, sheet) == []
        assert_on_the_lines(built, sheet, grids[sheet.number])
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
    found = [(i, g) for i, g in enumerate(page.placed.grid.glyphs) if g.cites]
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
    arrows = [(p, i, g) for p in found.pages for i, g in ends(p) if goes_out(p.placed.grid, g)]
    others = [(p, i, g) for p in found.pages for i, g in ends(p) if not goes_out(p.placed.grid, g)]
    assert arrows
    assert {o for _, _, g in others for o in g.cites} == {o for *_, g in arrows for o in g.cites}
    for these, those in ((arrows, others), (others, arrows)):
        for page, index, glyph in these:
            far = [place(p, i, style) for p, i, g in those if set(g.cites) & set(glyph.cites)]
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


# Each case is the rows of the first sheet, a block that starts at outputs side by side, and the pins
# that the block prints.
SIDE_BY_SIDE = {
    "two pins": (DRAWN, "power(T1.x1, T1.x2): load(M2)", ["X1", "X2"]),
    "two pins after a rail": (DRAWN, "power(HOT, T1.x1, T1.x2): load(M1)", ["X1", "X2"]),
    "a pin after a rail": (
        'T1.spare("X2")\n' + DRAWN,
        "power(HOT, T1.x1): load(M2)",
        ["X1"],
    ),
    "pins of two transformers": (
        'T1.spare("X2")\nT3.spare("X2")\n' + DRAWN + "    with power(L1, L2): load(T3)\n",
        "power(T1.x1, T3.x1): load(M2)",
        ["X1", "X1"],
    ),
}


@pytest.mark.parametrize("sheet", ["", 'with Sheet("B"):\n'], ids=["one sheet", "two sheets"])
@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize(("rows", "block", "pins"), SIDE_BY_SIDE.values(), ids=SIDE_BY_SIDE)
def test_outputs_side_by_side_have_room_for_their_names(
    rows: str, block: str, pins: list[str], style: Style, sheet: str
) -> None:
    """Issue 458: each output had a symbol of its own, and the names "T1:X1" and "T1:X2" met.

    `pages()` checks that no text of a page is too close to another one.
    """
    found = pages(ONE, f"{rows}{sheet}    with {block}\n", style)
    starts = [g for p in found.pages for g in p.placed.grid.glyphs if g.kind == "source"]
    assert [pin for g in starts for line in g.pins for pin in line if pin] == pins
    if sheet:
        assert_cited(found, style)


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_an_output_with_a_name_that_no_row_starts_from_has_the_name(style: Style) -> None:
    rows = DRAWN + '    with power(T1.x1("24h"), T1.x2("24n")): ...\n'
    (page,) = pages(ONE, rows, style).pages
    assert names(page) == [("point", "24h"), ("point", "24n")]


@pytest.mark.parametrize("spare", ['T1.spare("X2")\n', ""], ids=["spare", "not used"])
@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_an_output_with_no_wire_keeps_its_lead_and_has_no_name(spare: str, style: Style) -> None:
    rows = spare + DRAWN + 'with Sheet("B"):\n    with power(T1["X1"], ret=N): load(LT1)\n'
    found = pages(ONE, rows, style, *([] if spare else ["unconnected-pin"]))
    first = found.pages[0].placed
    assert names(found.pages[0]) == [("arrow", "1")]
    (index,) = [i for i, g in enumerate(first.grid.glyphs) if g.device == "T1"]
    assert first.glyphs[index].pin("out", 1) is not None
    slots = [e for e in first.entries if e.layer == "pins" and isinstance(e.at, AtSlot)]
    pins = {e.text for e in slots if isinstance(e.at, AtSlot) and e.at.glyph == index}
    assert pins == {"H1", "H2", "X1", "X2"}
    assert_cited(found, style)


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_a_transformer_with_a_figure_keeps_a_lead_with_the_name_of_each_output(
    style: Style,
) -> None:
    """The figure says where X1 and X2 go, so the leads have no line and no arrow."""
    rows = DRAWN + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT1)\n'
    found = pages(ONE.replace("Transformer", "Boxed"), rows, style)
    page = found.pages[0]
    assert names(page) == []
    (index,) = [i for i, g in enumerate(page.placed.grid.glyphs) if g.device == "T1"]
    sym = page.placed.glyphs[index]
    assert sym.pin("out", 0) is not None and sym.pin("out", 1) is not None
    assert {"X1", "X2"} <= {
        e.text for e in page.placed.entries if isinstance(e.at, AtSlot) and e.at.glyph == index
    }
    # A type that states no `sides` can take a figure for each group of pins.
    figures = [f for each in found.pages for f in each.figures if f.device == "T1"]
    zones = {t.pin: t.zone.text for f in figures for t in f.terminals if t.zone is not None}
    second = found.pages[1].placed.grid.label
    assert zones["X1"].startswith(f"({second}")
    # X2 is the return of the block on sheet B. No symbol there draws it, so its name counts.
    assert zones["X2"].startswith(f"({second}")
    first = found.pages[0].placed.grid.label
    assert {pin for pin, zone in zones.items() if zone.startswith(f"({first}-")} == {"H1", "H2"}


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_a_center_tap_with_a_figure_keeps_three_bare_leads(style: Style) -> None:
    """X3 has a line of its own, with no pin of the primary beside it."""
    rows = (
        DRAWN
        + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT1)\n'
        + '    with power(T1["X3"], ret=T1["X2"]): load(LT2)\n'
    )
    page = pages('BoxedTapped("T1")', rows, style).pages[0]
    (glyph,) = [g for g in page.placed.grid.glyphs if g.device == "T1"]
    assert [name for _, name in glyph.pins] == ["X1", "X2", "X3"]
    assert [cell.e for cell in page.placed.grid.cells.values() if cell.e is not None] == []


@pytest.mark.parametrize("lead", ["figure", "no wire"])
def test_the_check_of_the_grid_reports_a_wrong_name_at_a_bare_lead(lead: str) -> None:
    """Two names in the wrong order, one name twice, a missing name, and no names."""
    device = ONE.replace("Transformer", "Boxed") if lead == "figure" else ONE
    spare = "" if lead == "figure" else 'T1.spare("X1", "X2")\n'
    block = 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT1)\n'
    rows = spare + DRAWN + (block if lead == "figure" else "")
    built = build(drawing(device, rows))
    sheet = built.sheets[0]
    found = composed(built, sheet, WAYS["us"])
    assert flaws(found, built, sheet) == []
    (index,) = [i for i, g in enumerate(found.glyphs) if g.device == "T1"]
    ins = [name for name, _ in found.glyphs[index].pins]
    for outs in (("X2", "X1"), ("X1", "X1"), ("X1", None), (None, None)):
        glyphs = list(found.glyphs)
        glyphs[index] = replace(glyphs[index], pins=tuple(zip(ins, outs, strict=True)))
        wrong = replace(found, glyphs=tuple(glyphs))
        assert any("bare leads" in each for each in flaws(wrong, built, sheet)), outs


BLOCK = 'with Sheet("B"):\n    with power(T1["X1", "X2"]): load(T2)\n'
LAST = 'with Sheet("C"):\n    with power(T2["X1"], ret=T2["X2"]): load(LT1)\n'
OWN = '    with power(T1["X1"], ret=T1["X2"]): load(LT1)\n'

FED = 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): '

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
        'Pair("T1")',
        'T3.spare("X2")\n'
        + DRAWN
        + "    with power(L1, L2): load(T3)\n"
        + 'with Sheet("B"):\n    with power(T1.secondary, T3["X1"]): load(M1)\n',
    ),
    "two blocks from two outputs": (
        ONE,
        DRAWN + BLOCK + '    with power(T1["X1", "X2"]), wire(FU1): load(M2)\n' + LAST,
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
    "names with long texts": (
        'Tapped("T1")',
        'A, C, H = T1.x1("120VAC-CONTROL-HOT"), T1.x2("CONTROL-NEUTRAL"), T1.x3("240VAC-HEATERS")\n'
        + DRAWN
        + 'with Sheet("B"):\n    with power(A, ret=C): load(LT1)\n    with power(H, ret=C): load(LT2)\n',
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


STARTS = {
    "a feed to a terminal that the sheet of the symbol starts from": (
        DRAWN + '    with power(TB[1], ret=T1["X2"]): load(LT1)\n' + FED + "feed(TB[1])\n",
        ["arrow", "point"],
    ),
    "a row through a terminal that the sheet of the symbol starts from": (
        DRAWN
        + '    with power(TB[1], ret=T1["X2"]): load(LT1)\n'
        + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]), wire(TB[1]): load(LT2)\n',
        ["arrow", "arrow"],
    ),
    "a feed from X2 to a terminal that the sheet of the symbol starts from": (
        DRAWN
        + '    with power(TB[1], ret=T1["X1"]): load(LT1)\n'
        + 'with Sheet("B"):\n    with power(T1["X2"], ret=T1["X1"]): feed(TB[1])\n',
        ["point", "arrow"],
    ),
    "a row from X2 through a terminal that the sheet of the symbol starts from": (
        DRAWN
        + '    with power(TB[1], ret=T1["X1"]): load(LT1)\n'
        + 'with Sheet("B"):\n    with power(T1["X2"], ret=T1["X1"]), wire(TB[1]): load(LT2)\n',
        ["arrow", "arrow"],
    ),
    "feeds to two terminals that the sheet of the symbol uses": (
        DRAWN
        + "    with power(TB[1], ret=TB[2]): load(LT1)\n"
        + 'with Sheet("B"):\n    with power(T1["X1", "X2"]): feed(TB[1, 2])\n',
        ["arrow", "arrow"],
    ),
    "a row through two terminals that the sheet of the symbol uses": (
        DRAWN
        + "    with power(TB[1], ret=TB[2]): load(LT1)\n"
        + 'with Sheet("B"):\n    with power(T1["X1", "X2"]), wire(TB[1, 2]): load(M2)\n',
        ["arrow", "arrow"],
    ),
    "the sheet of the feed before the sheet of the symbol": (
        FED + "feed(TB[1])\n" + DRAWN + '    with power(TB[1], ret=T1["X2"]): load(LT1)\n',
        ["arrow", "point"],
    ),
    "a terminal and more wires of the output": (
        DRAWN
        + '    with power(TB[1], ret=T1["X2"]): load(LT1)\n'
        + FED
        + "feed(TB[1])\n"
        + 'with Sheet("C"):\n    with power(T1["X1"], ret=TB[2]): load(LT2)\n'
        + '    with power(T1["X2"]): feed(TB[2])\n',
        ["arrow", "arrow"],
    ),
    "a terminal that the sheet of the symbol starts from into a transformer": (
        DRAWN
        + "    with power(TB[1, 2]): load(T2)\n"
        + 'with Sheet("B"):\n    with power(T1["X1", "X2"]): feed(TB[1, 2])\n'
        + LAST,
        ["arrow", "arrow"],
    ),
}
"""The sheet of T1 starts a block from the terminal where another sheet ends a wire of the output.

Each drawing comes with the kinds of the names of X1 and X2 at T1, from the top track down.
"""


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize(("rows", "kinds"), STARTS.values(), ids=STARTS)
def test_a_terminal_of_an_output_can_be_on_the_sheet_of_the_symbol_too(
    rows: str, kinds: list[str], style: Style
) -> None:
    """The sheet draws both ends of the wire, and only the other sheet draws the line between them."""
    found = pages(ONE, rows, style)
    assert [kind for page in found.pages for kind, _ in names(page)][:2] == kinds
    assert_cited(found, style)


# With 100 blocks, the loops of T1 grow with the gap between its lines and reach the name H2 in the
# us-upright way. `ferrule.symbols._windings` draws them.
@pytest.mark.parametrize(
    ("way", "count"),
    [*((way, count) for way in WAYS for count in (16, 40)), ("us", 100), ("iec", 100)],
)
def test_an_arrow_cites_every_block_and_each_reference_has_room(way: str, count: int) -> None:
    """The references after an arrow go on to more lines (#513)."""
    style = WAYS[way]
    rows = 'A, B = T1.x1("120V"), T1.x2("0V")\n' + DRAWN + 'with Sheet("B"):\n'
    blocks = [f"    with power(A, ret=B): load(LT{n})\n" for n in range(1, count + 1)]
    assert_cited(pages(ONE, rows + "".join(blocks), style), style)


PLAIN = {
    "a block that feeds nothing": (
        ONE,
        DRAWN + OWN + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): ...\n',
        [("point", "1"), ("point", "2")],
        [],
    ),
    "a return that no load of the sheet uses": (
        ONE,
        "LT2.pin(Return, N)\n"
        + DRAWN
        + OWN
        + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT2)\n',
        [("arrow", "1"), ("point", "2")],
        ["pin-two-points"],
    ),
}


SHORT = {
    "a return that only a sensor of the sheet uses": (
        "LT1.pin(Return, N)\n"
        + DRAWN
        + 'with Sheet("B"):\n    with power(T1["X1"], ret=T1["X2"]), wire(PX1): load(LT1)\n',
        ["1", "3"],
        ["pin-two-points"],
    ),
    "the pins of a device with a figure": (
        'PS1.pin("L", T1["X1"]).pin("N", T1["X2"]).pin(Earth, PE)\n'
        + DRAWN
        + 'with Sheet("B"):\n    with power(PS1["+"], ret=PS1["-"]): load(LT1)\n',
        ["3", "4"],
        [],
    ),
    "the Return pin of a sensor": (
        'PX1.pin(Return, T1["X2"])\nLT1.pin(Return, N)\n'
        + DRAWN
        + 'with Sheet("B"):\n    with power(T1["X1"]), wire(PX1): load(LT1)\n',
        ["1", "3"],
        [],
    ),
}
"""Drawings where only a short line on another page goes to X2: at a figure, or under a sensor."""


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize(("rows", "said", "errors"), SHORT.values(), ids=SHORT)
def test_an_output_that_only_a_short_line_goes_to_has_an_arrow(
    rows: str, said: list[str], errors: list[str], style: Style
) -> None:
    """`pages()` checks that the text at the short line cites the arrow, and the arrow the text (#264)."""
    found = pages(ONE, rows, style, *errors)
    assert names(found.pages[0]) == [("arrow", name) for name in said]
    assert all(end.words for end in page_checks.line_ends(found.pages[0]) if end.text in said)


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize(("device", "rows", "said", "errors"), PLAIN.values(), ids=PLAIN)
def test_an_output_that_no_name_of_another_sheet_can_cite_has_no_arrow(
    device: str, rows: str, said: list[tuple[str, str]], errors: list[str], style: Style
) -> None:
    found = pages(device, rows, style, *errors)
    assert names(found.pages[0]) == said
    for page in found.pages:
        assert all(printed(page, index) for index, _ in ends(page))


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_a_pin_that_joins_an_output_to_a_terminal_leaves_no_fault(style: Style) -> None:
    """The build doesn't accept the `.pin()` as a feed of the terminal, and the page draws its wire at X1."""
    rows = 'T1.pin("X1", TB[1])\n' + DRAWN + '    with power(TB[1], ret=T1["X2"]): load(LT1)\n'
    found = pages(ONE, rows, style, "not-fed")
    assert names(found.pages[0]) == [("point", "1"), ("point", "2")]


OTHERS = {
    "a load": ('with power(T1["X1"], ret=T1["X2"]): load(LT2)', None),
    "a feed to terminals": (
        'with power(T1["X1", "X2"]): feed(TB[1, 2])',
        "with power(TB[1], ret=TB[2]): load(LT1)",
    ),
    "a row through a terminal": (
        'with power(T1["X1"], ret=T1["X2"]), wire(TB[1]): load(LT2)',
        'with power(TB[1], ret=T1["X2"]): load(LT1)',
    ),
    "a bank": (
        'with power(T1["X1"], ret=TC.B), wire(TC.A): load(LT2)\n    with power(T1["X2"]): feed(TC.B)',
        "with power(TC.A, ret=TC.B): load(LT1)",
    ),
    "a supply name": (
        "with power(A, ret=B): load(LT2)",
        "with power(A, ret=B): load(LT1)",
    ),
    "a second transformer": (
        'with power(T1["X1", "X2"]): load(T2)',
        'with power(T2["X1"], ret=T2["X2"]): load(LT1)',
    ),
}
"""A block of another sheet, and a block of the sheet of the symbol that starts where that one ends."""
OWNS = {"no own block": 0, "an own block from its end": 1, "an own block from the output": 2}


@pytest.mark.parametrize(
    ("other", "own", "second", "before", "style"),
    cross(OTHERS, OWNS, {"one": False, "two": True}, {"after": False, "before": True}, WAYS),
)
def test_each_wire_of_an_output_is_on_its_line(
    other: tuple[str, str | None], own: int, second: bool, before: bool, style: Style
) -> None:
    """`pages()` holds the line of each output against the wires of the build, and allows no finding."""
    out, start = other
    block = [None, start, 'with power(T1["X1"], ret=T1["X2"]): load(LT3)'][own]
    third = 'with Sheet("C"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT4)\n'
    first = DRAWN + (f"    {block}\n" if block else "")
    rest = [f'with Sheet("B"):\n    {out}\n']
    if second:
        rest.append(third)
    if "load(T2)" in out and own != 1:
        rest.append('with Sheet("D"):\n    with power(T2["X1"], ret=T2["X2"]): load(LT5)\n')
    rows = "".join([*rest, first] if before else [first, *rest])
    if "power(A" in out:
        # Each block starts from the name.
        rows = rows.replace('T1["X1"]', "A").replace('T1["X2"]', "B")
        rows = 'A, B = T1.x1("120V"), T1.x2("0V")\n' + rows
    found = pages(ONE, rows, style)
    assert_cited(found, style)


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_a_block_from_a_bank_that_another_sheet_feeds_needs_no_jumper_bar(style: Style) -> None:
    """The drawing of issue #561. The bars of TC are in the terminal list and on no line."""
    test_each_wire_of_an_output_is_on_its_line(OTHERS["a bank"], 1, False, False, style)


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_an_output_that_a_ground_row_of_another_sheet_grounds_is_cited(style: Style) -> None:
    rows = 'with Sheet("B"):\n    with power(T1["X2"]): feed(PE)\n'
    rows += '    with power(T1["X1"], ret=T1["X2"]): load(LT1)\n'
    assert_cited(pages(ONE, DRAWN + rows, style), style)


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
    built = build(text, *(["outside-location"] if lost else []))
    (warning,) = package(built, style).findings
    assert warning.code == "earth-not-drawn"
    assert "no sheet draws the wire from T1:X2 to PE" in warning.problem


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize("at", [0, 2], ids=["the arrow", "the name on the other sheet"])
def test_the_page_check_reports_a_lost_output_beside_an_arrow_of_the_same_point(
    at: int, style: Style
) -> None:
    """The arrow of the name FEED has the point of X1 too, so a check of the points finds no fault."""
    rows = (
        DRAWN
        + '    with power(T1["X1"], ret=T1["X2"]):\n        with wire(TB[1]) as FEED: load(LT1)\n'
    )
    rows += 'with Sheet("B"):\n    with power(FEED, ret=T1["X2"]): load(LT2)\n'
    rows += 'with Sheet("C"):\n    with power(T1["X1"], ret=T1["X2"]): load(LT3)\n'
    built = build(drawing(ONE, rows))
    found = package(built, style)
    assert found.findings == ()
    assert_cited(found, style)
    sheet = built.sheets[at]
    grid = composed(built, sheet, style)
    assert_on_the_lines(built, sheet, grid)
    assert nets.check(grid, built, sheet) == []
    glyphs = tuple(replace(g, cites=()) if X1 in g.cites else g for g in grid.glyphs)
    assert glyphs != grid.glyphs
    (fault,) = nets.check(replace(grid, glyphs=glyphs), built, sheet)
    assert (fault.kind, fault.ends) == ("undrawn", (X1,))


def swapped(grid: Grid) -> Grid:
    """Return *grid* with the outputs of its two arrows the other way round."""
    first, last = (i for i, g in enumerate(grid.glyphs) if g.kind == "arrow" and g.cites)
    glyphs = [*grid.glyphs]
    glyphs[first] = replace(grid.glyphs[first], cites=grid.glyphs[last].cites)
    glyphs[last] = replace(grid.glyphs[last], cites=grid.glyphs[first].cites)
    return replace(grid, glyphs=tuple(glyphs))


def without_one(grid: Grid) -> Grid:
    """Return *grid* with one name less that cites X2."""
    at = next(i for i, g in enumerate(grid.glyphs) if X2 in g.cites)
    glyphs = [*grid.glyphs]
    glyphs[at] = replace(grid.glyphs[at], cites=())
    return replace(grid, glyphs=tuple(glyphs))


@pytest.mark.parametrize(
    ("at", "change", "pins", "said"),
    [
        (0, swapped, {X1, X2}, "the reference at the arrow of T1:X2 is wrong or missing"),
        (1, without_one, {X2}, "the reference at the name of T1:X2 is wrong or missing"),
    ],
)
def test_the_page_check_reports_a_name_that_cites_the_wrong_output(
    at: int, change: Callable[[Grid], Grid], pins: set[PinId], said: str
) -> None:
    """The sheet as a whole still cites each output, so only a check of each name finds the fault."""
    rows = DRAWN + BLOCK + '    with power(T1["X1"], ret=T1["X2"]): load(LT2)\n' + LAST
    built = build(drawing(ONE, rows))
    sheet = built.sheets[at]
    grid = composed(built, sheet)
    assert nets.check(grid, built, sheet) == []
    faults = nets.check(change(grid), built, sheet)
    assert {fault.kind for fault in faults} == {"misnamed"}
    assert {end for fault in faults for end in fault.ends} == pins
    (warning,) = mismatches(built, sheet, [change(grid)])
    assert said in warning.problem


def test_the_page_check_reports_a_wire_that_is_not_on_the_line_of_its_output() -> None:
    """The line and the arrow stand, and the other end of the wire is a terminal of the same sheet."""
    built = build(drawing(ONE, next(iter(STARTS.values()))[0]))
    sheet = built.sheets[0]
    grid = composed(built, sheet)
    cells = {
        at: replace(cell, east=replace(cell.east, wires=()))
        if cell.east is not None and cell.east.point == X1
        else cell
        for at, cell in grid.cells.items()
    }
    (fault,) = nets.check(replace(grid, cells=cells), built, sheet)
    assert (fault.kind, fault.ends, str(fault.wire)) == ("undrawn", (X1,), "T1:X1>TB:1")
