"""The mark of a wire on the pages: the slash across the wire, with what the drawing states beside it."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
import test_shapes as shapes
from crossed import cross
from test_grid import SAMPLED_SHAPES, SHAPES, ladders
from test_strips import build_any
from ways import WAYS

import ferrule
from ferrule import fonts, symbols
from ferrule.built import BuiltProject
from ferrule.grid.cells import cells_of
from ferrule.grid.layers import AtWire
from ferrule.grid.page import Package, Page, draw, package
from ferrule.grid.place import overlaps
from ferrule.grid.sheet import placed
from ferrule.scene import Box, Line
from ferrule.svg import svg

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN, FIELD = Location("Main"), Location("Field")
with MAIN:
    A, B, C = Rail.supply("A", "B", "C", volts="480vac")
    L1, N = Rail.supply("L1", neutral="N", volts="120vac")
    PE = Rail.earth("PE")
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE{ps1})
    DC_24V, DC_0V = PS1.pos("24vdc"), PS1.neg("0vdc")
    R1, R2, R3 = (ControlRelay(f"R{{i}}").spare("13", "14") for i in (1, 2, 3))
    R9 = ControlRelay("R9")
    TB = Strip("TB", T=Terminals(4))
    C1 = Contactor("C1")
with FIELD:
    M1 = Motor("M1").pin(Earth, PE{m1})
    LS1, LS2, LS3, LS4 = (LimitSwitch(f"LS{{i}}", "Guard door closed") for i in (1, 2, 3, 4))
CBL = Cable("CBL1", cores=["BN", "BU", 3, 4], ends=(MAIN, FIELD))
with Sheet("Power"):
    with power(A, B, C), wire(C1("4,5,6"{c1})): load(M1)
    with power(L1, ret=N): load(PS1)
with Sheet("Control"):
    with power(DC_24V, ret=DC_0V):
        load(C1)
        with wire(LS1("1234567"{ls1})): load(R1)
        with wire(LS2("14"{ls2}), LS3("15"{ls3})): load(R2)
        with wire(TB[1], CBL[3], LS4("16"{ls4}), CBL[4], TB[2]): load(R3)
R9.pin("A1", DC_24V).pin("A2", DC_0V).spare("13", "14")
"""
COLORS = {
    "ps1": "GRN/YEL",
    "m1": "GRN/YEL",
    "c1": "BRN,ORG,YEL",
    "ls1": "ORG",
    "ls2": "PNK",
    "ls3": "WHT/VIO",
    "ls4": "TAN",
}


# What a place states after its color, and the words that the mark then has after the color.
MORE = {
    "a color": ("", ""),
    "all three": (', gauge="14 AWG", kind="High temp"', " 14 AWG HIGH TEMP"),
}


def drawn(*colored: str, more: str = "") -> str:
    """Return the drawing with a stated color, and *more*, at each place of *colored*."""
    stated = {k: f', color="{v}"{more}' if k in colored else "" for k, v in COLORS.items()}
    return HEAD.format(**stated)


@dataclass(frozen=True)
class Mark:
    """A mark on a page: its words, its slash, the box of its words and where it stands."""

    words: str
    slash: Line
    box: Box
    at: AtWire


def marks(page: Page) -> list[Mark]:
    """Return the marks that the rows of *page* print."""
    put = page.placed
    found = []
    for each in put.puts:
        at = put.entries[each.entry].at
        if isinstance(at, AtWire):
            (text,), (slash,) = each.texts, each.shapes
            assert isinstance(slash, Line)
            found.append(Mark(text.text, slash, fonts.box(text, put.style), at))
    return found


def pages_of(tmp_path: Path, text: str, way: str) -> tuple[BuiltProject, Package]:
    built = build_any(tmp_path, text)[1]
    assert not [f for f in built.findings if f.level == "error"]
    return built, package(built, WAYS[way])


def apart(a: Box, b: Box) -> float:
    """Return the gap between two boxes along the axis that keeps them apart, or less than 0."""
    return max(
        b.x - a.x - a.w,
        a.x - b.x - b.w,
        b.y - a.y - a.h,
        a.y - b.y - b.h,
    )


@pytest.mark.parametrize("states", MORE)
@pytest.mark.parametrize("way", WAYS)
def test_each_wire_with_a_stated_color_has_a_slash_and_the_color_beside_it(
    tmp_path: Path, way: str, states: str
) -> None:
    more, words = MORE[states]
    _, pages = pages_of(tmp_path, drawn(*COLORS, more=more), way)
    assert not [f for f in pages.findings if f.code in ("page-crowded", "mark-not-drawn")]
    printed = sorted(mark.words for page in pages.pages for mark in marks(page))
    # A cable and a terminal cut the wire with number 16 into three. Two of them are the core.
    each = ["BRN", "GRN/YEL", "ORG", "ORG", "PNK", "TAN", "WHT/VIO", "YEL"]
    assert printed == [color + words for color in each]
    for page in pages.pages:
        assert overlaps(page.placed) == []


@pytest.mark.parametrize("states", MORE)
@pytest.mark.parametrize("way", WAYS)
def test_the_number_stands_alone_and_the_mark_is_clear_of_each_text(
    tmp_path: Path, way: str, states: str
) -> None:
    _, pages = pages_of(tmp_path, drawn(*COLORS, more=MORE[states][0]), way)
    for page in pages.pages:
        put = page.placed
        texts = [
            (text, fonts.box(text, put.style))
            for each in put.puts
            if not isinstance(put.entries[each.entry].at, AtWire)
            for text in each.texts
        ]
        assert not [text.text for text, _ in texts if " " in text.text and text.text[0] in "1456"]
        for mark in marks(page):
            whole = symbols.ink((mark.slash,), put.style)
            for text, box in texts:
                assert apart(mark.box, box) > 0, (mark.words, text.text)
                assert apart(whole, box) > 0, (mark.words, text.text)


@pytest.mark.parametrize("states", MORE)
@pytest.mark.parametrize("way", WAYS)
def test_the_slash_crosses_its_own_wire_between_two_symbols(
    tmp_path: Path, way: str, states: str
) -> None:
    _, pages = pages_of(tmp_path, drawn(*COLORS, more=MORE[states][0]), way)
    for page in pages.pages:
        put = page.placed
        for mark in marks(page):
            glyph = put.grid.glyphs[mark.at.glyph]
            assert mark.slash.role == "detail"
            along, across = put.flow.spans(symbols.ink((mark.slash,), put.style))[::2]
            if mark.at.pin == "in":
                track, column = cells_of(glyph)[mark.at.line]
                x, y = put.at(mark.at)
                assert put.flow.across(x, y) == pytest.approx(put.tracks[track].at)
                assert along < put.columns[column].mid
                assert across < put.tracks[track].at
            for index, symbol in enumerate(put.glyphs):
                if index != mark.at.glyph:
                    assert apart(mark.box, symbol.box) > 0, mark.words


@pytest.mark.parametrize("way", WAYS)
def test_the_marks_of_three_lines_stand_over_each_other(tmp_path: Path, way: str) -> None:
    _, pages = pages_of(tmp_path, drawn("c1"), way)
    page = next(page for page in pages.pages if marks(page))
    flow = page.placed.flow
    found = marks(page)
    assert [mark.words for mark in found] == ["BRN", "ORG", "YEL"]
    assert len({round(flow.along(mark.slash.x1, mark.slash.y1), 6) for mark in found}) == 1
    boxes = [mark.box for mark in found] + [
        symbols.ink((mark.slash,), page.placed.style) for mark in found
    ]
    for k, box in enumerate(boxes):
        others = [other for j, other in enumerate(boxes) if j != k and j % 3 != k % 3]
        assert all(apart(box, other) > 0 for other in others)


@pytest.mark.parametrize("way", WAYS)
def test_with_no_stated_color_nothing_on_a_page_moves(tmp_path: Path, way: str) -> None:
    """A drawing has marks only where it states a color, and the other pages stay the same.

    A mark on page 3 makes its run longer. So a reference of page 2 can name
    another zone of page 3, and only the letter of the zone differs then.
    """
    with_marks, plain = (pages_of(tmp_path, text, way)[0] for text in (drawn("ls2"), drawn()))
    pages, bare = package(with_marks, WAYS[way]), package(plain, WAYS[way])
    assert not any(marks(page) for page in bare.pages)
    marked, unmarked = (
        re.sub(r"\(3-[A-Z]-", "(3-?-", svg(draw(built, found.pages[0])))
        for built, found in ((with_marks, pages), (plain, bare))
    )
    assert marked == unmarked


@pytest.mark.parametrize("states", MORE)
@pytest.mark.parametrize("way", WAYS)
def test_a_wire_of_a_pin_that_no_row_draws_has_its_mark_on_the_figure(
    tmp_path: Path, way: str, states: str
) -> None:
    more, words = MORE[states]
    # Pins on the left, the right and the bottom of the block, and a row that draws one more.
    text = (
        drawn("ps1", more=more)
        + """\
from ferrule.hardware.automationdirect import C0_10DD2E_D
with MAIN:
    PLC1 = C0_10DD2E_D("PLC1").pin(Earth, PE).pin({("V1", "V2", "24vdc"): DC_24V})
    PLC1.pin({("C1", "C2", "C0", "0V"): DC_0V}, color="WHT/VIO")
    PLC1.spare("ETH", *[f"X{i}" for i in range(2, 9)], *[f"Y{i}" for i in range(1, 7)])
    R8 = ControlRelay("R8").pin("A1", DC_24V).pin("A2", DC_0V)
with Sheet("Inputs"):
    with power(DC_24V), wire(R8("21")): sense(PLC1.x[1])
""".replace(', color="WHT/VIO"', f', color="WHT/VIO"{more}')
    )
    _, pages = pages_of(tmp_path, text, way)
    assert not [f for f in pages.findings if f.code in ("page-crowded", "mark-not-drawn")]
    said = {}
    for page in pages.pages:
        for figure in page.figures:
            boxes = [place.box(page.placed.style) for place in figure.texts]
            for terminal in figure.terminals:
                if (mark := terminal.marking(page.placed.style)) is None:
                    continue
                slash, text_beside = mark
                said[figure.device, terminal.pin] = text_beside.text
                for one in (
                    symbols.ink((slash,), page.placed.style),
                    fonts.box(text_beside, page.placed.style),
                ):
                    assert all(apart(one, box) > 0 for box in boxes), (terminal.pin, said)
                    assert apart(one, figure.box) > 0
    assert said == {("PS1", "PE"): f"GRN/YEL{words}"} | {
        ("PLC1", pin): f"WHT/VIO{words}" for pin in ("C1", "C2", "C0", "0V")
    }


WORDS = {"a color": ("WHT/BLU",), "all three": ("WHT/BLU", "14 AWG", "HIGH TEMP")}


@pytest.mark.parametrize(
    ("name", "way", "words"), cross(SAMPLED_SHAPES, {way: way for way in WAYS}, WORDS)
)
def test_a_mark_on_each_wire_of_a_composed_drawing_stands_on_nothing(
    name: str, way: str, words: tuple[str, ...]
) -> None:
    built = ferrule.build(shapes._record(SHAPES[name]))
    wires = tuple(replace(wire, mark=words) for wire in built.wires)
    marked = replace(built, wires=wires)
    for sheet in ladders(built):
        plain, found = placed(built, sheet, WAYS[way]), placed(marked, sheet, WAYS[way])
        assert any(isinstance(entry.at, AtWire) for entry in found.entries)
        # A mark lengthens its line, so it can also free a text that stood on another.
        assert len(overlaps(found)) <= len(overlaps(plain))


def test_a_mark_that_no_page_prints_is_an_info(tmp_path: Path) -> None:
    text = drawn().replace('R9.pin("A1", DC_24V)', 'R9.pin("A1", DC_24V, color="ORG")')
    # No row draws R9, so its box prints the mark.
    _, pages = pages_of(tmp_path, text, "us")
    assert "ORG" in {
        each.mark for page in pages.pages for f in page.figures for each in f.terminals
    }
    assert "mark-not-drawn" not in {f.code for f in pages.findings}
    # A row draws the contact of R9, and no page draws the wire to the coil.
    text = text.replace("        load(C1)\n", "        with wire(R9.contact): load(C1)\n")
    text = text.replace('.pin("A2", DC_0V).spare("13", "14")', '.pin("A2", DC_0V)')
    _, pages = pages_of(tmp_path, text, "us")
    (info,) = [f for f in pages.findings if f.code == "mark-not-drawn"]
    assert info.level == "info"
    assert "ORG beside the wire from" in info.problem
    assert "R9:A1" in info.problem
