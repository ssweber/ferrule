"""The check of a page takes the terminals of a jumper bar for one place (decisions #260)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import pytest
import test_shapes as shapes
from bank_shapes import BANKS, COMBS, _drawing, _sheets, random_banks
from crossed import HYPOTHESIS
from test_grid import lost_lines
from ways import STYLES

import ferrule
from ferrule.built import BuiltProject, BuiltSheet
from ferrule.grid.cells import Grid, Port
from ferrule.grid.nets import check_pages
from ferrule.grid.page import package
from ferrule.grid.text import dump
from ferrule.ids import NodeId, PinId, TerminalId
from ferrule.style import PRESETS

# Drawings in which a row enters a bank past its feed in a way of its own.
PAST = {
    "a row and an Or that starts at a terminal": _drawing(
        "A=Bank(8)",
        _sheets(
            "P > N / with wire(TB.A, LS1): load(R1) / with wire(Or(And(TB.A, LS2), LS3)): load(R2)"
        ),
    ),
    "two rows behind one switch": _drawing(
        "A=Bank(8)",
        _sheets(
            "P > N / with wire(LS9):"
            " /     with wire(TB.A, LS1): load(R1)"
            " /     with wire(Or(And(TB.A, LS2), LS3)): load(R2)"
        ),
    ),
    "a comb, and a block that a row of the other bank is in": _drawing(
        "A=Bank(5), J=Comb(), B=Bank(8)",
        _sheets("P > N / feed(TB.A) / TB.B > N / with wire(TB[4], LS1): load(R1) / load(R2)"),
    ),
}
DRAWINGS = {**BANKS, **COMBS, **PAST}


def _built(text: str) -> BuiltProject:
    """Build the drawing *text*, which has no error."""
    built = ferrule.build(shapes._record(text))
    assert built.errors == []
    return built


def _unmatched(built: BuiltProject, style: str = "us") -> list[str]:
    """Return the messages of the findings that say that a page does not draw the wiring."""
    codes = ("page-mismatch", "wire-not-drawn")
    return [f.message for f in package(built, STYLES[style]).findings if f.code in codes]


def _pages(built: BuiltProject) -> Iterator[tuple[BuiltSheet, Grid]]:
    """Yield each page of a drawing whose sheets take one page each, with its sheet."""
    sheets = {str(sheet.number): sheet for sheet in built.sheets}
    for page in package(built, PRESETS["us"]).pages:
        found = page.placed.grid
        if found.label in sheets:
            yield sheets[found.label], found


def _to(page: Grid, pin: NodeId, other: NodeId) -> Grid:
    """Return *page* with *other* in each cell that draws *pin*."""
    cells = {
        at: replace(cell, w=replace(cell.w, pin=other))
        if cell.w is not None and cell.w.pin == pin
        else cell
        for at, cell in page.cells.items()
    }
    return replace(page, cells=cells)


@pytest.mark.parametrize("style", sorted(STYLES))
@pytest.mark.parametrize("name", sorted(DRAWINGS))
def test_the_pages_of_a_bank_match_the_wiring(name: str, style: str) -> None:
    assert _unmatched(_built(DRAWINGS[name]), style) == []


@pytest.mark.parametrize(
    "first", [0, *(pytest.param(n, marks=HYPOTHESIS) for n in range(50, 1000, 50))]
)
def test_the_pages_of_a_random_bank_match_the_wiring(first: int) -> None:
    for seed in range(first, first + 50):
        built = ferrule.build(shapes._record(random_banks(seed)))
        assert _unmatched(built) == [], f"seed {seed}"


@pytest.mark.parametrize("name", sorted({**BANKS, **PAST}))
def test_the_check_reports_each_line_lost_at_a_bank(name: str) -> None:
    assert lost_lines(_built(DRAWINGS[name])) == []


_TWO_BANKS = _drawing(
    "A=Bank(4), B=Bank(4)",
    _sheets(
        "P > N / with wire(TB.A, LS1): load(R1) / with wire(TB.B, LS2): load(R2)",
        "P > N / with wire(TB.A, LS3): load(R3)",
    ),
)


def test_a_line_to_another_terminal_of_the_bar_is_true() -> None:
    """Sheet B draws the line from P to LS3 through TB:2, and TB:4 is on the same bar.

    The row names TB:2, so the sheet still asks for its cell.
    """
    built = _built(_TWO_BANKS)
    (_, (sheet, page)) = _pages(built)
    moved = _to(page, TerminalId("TB", "2"), TerminalId("TB", "4"))
    assert [fault.text for fault in check_pages([moved], built, sheet)] == ["TB:2"]


def test_a_line_to_a_terminal_of_another_bank_is_false() -> None:
    """P feeds TB:5 too, but no wire joins its bar to LS3."""
    built = _built(_TWO_BANKS)
    (_, (sheet, page)) = _pages(built)
    wrong = _to(page, TerminalId("TB", "2"), TerminalId("TB", "5"))
    assert "false" in {fault.kind for fault in check_pages([wrong], built, sheet)}


def test_a_comb_makes_two_banks_one_bar() -> None:
    """The same two banks with a comb between them let TB:5 stand for TB:2."""
    text = _TWO_BANKS.replace("A=Bank(4), B", "A=Bank(4), J=Comb(), B")
    built = _built(text)
    (_, (sheet, page)) = _pages(built)
    drawn = {c.w.pin for c in page.cells.values() if c.w and isinstance(c.w.pin, TerminalId)}
    (pin,) = drawn
    for number in ("1", "5"):
        moved = _to(page, pin, TerminalId("TB", number))
        assert [fault.text for fault in check_pages([moved], built, sheet)] == [str(pin)]


def test_a_line_between_two_pins_of_a_joins_is_false() -> None:
    """PS1 joins +V1 and +V2 inside, so a line between them shows a wire that nobody runs."""
    built = _built(BANKS["bank, two screws of one supply"])
    (_, (sheet, page)) = _pages(built)
    cells = {
        at: replace(cell, w=Port(PinId("PS1", "+V1"), cell.w.point))
        if cell.w is not None and cell.w.pin == TerminalId("TB", "3")
        else cell
        for at, cell in page.cells.items()
    }
    faults = check_pages([replace(page, cells=cells)], built, sheet)
    assert "false" in {fault.kind for fault in faults}


def test_a_return_to_one_terminal_prints_the_terminal() -> None:
    """Each port of the box returns to a terminal that the drawing names, and the rail says which."""
    built = _built(BANKS["bank, a box of terminals in the field"])
    text = "\n".join(dump(page) for _, page in _pages(built))
    assert [n for n in range(1, 5) if f"<BOX1-{n}.3 / 0V>" in text] == [1, 2, 3, 4]
    assert "<BOX1 / 0V>" not in text


def test_a_rail_from_a_bank_never_gives_a_terminal_outside_the_bank() -> None:
    """The return of R1 goes through TB:1 on its way to bank A, so TB-1 is no name of the rail."""
    built = _built(BANKS["bank, a return through a terminal of no bank"])
    pages = [dump(page) for _, page in _pages(built)]
    assert any("<TB / N>" in page for page in pages)
    assert not any("<TB-1 / N>" in page for page in pages)


def test_a_return_stub_of_an_iec_page_gives_the_terminal() -> None:
    """An IEC page draws no right rail for a block without loads, so the stub gives the terminal."""
    built = _built(BANKS["bank, a box of terminals in the field"])
    texts = {
        line.text
        for page in package(built, PRESETS["iec"]).pages
        for put in page.placed.puts
        for line in put.texts
    }
    assert {f"BOX1-{n}.3 / 0V" for n in range(1, 5)} <= texts
