"""Each return at a bank or a terminal goes straight across to the line of the strip."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from bank_shapes import _drawing, _sheets
from stamps import sheet_faults
from test_grid import ladders
from test_strips import build_any
from ways import WAYS

from ferrule.built import BuiltProject
from ferrule.grid.cells import Cell, Grid
from ferrule.grid.nets import check
from ferrule.grid.page import package
from ferrule.grid.sheet import composed
from ferrule.grid.stamp import stamp
from ferrule.ids import PinId, TerminalId, WireId
from ferrule.style import Style


def panel(strip: str, ret: str, loads: int, feed: str = "TB1.N", apart: bool = False) -> str:
    """Return a drawing with *loads* relays under `ret=` *ret*, where *strip* declares TB1.

    0 V feeds *feed*, on a sheet of its own with *apart*.
    """
    tags = range(1, loads + 1)
    lines = [
        "from ferrule import *",
        "from ferrule.hardware.generic import *",
        'P, N = Rail.supply("24vdc", "0vdc", volts="24vdc")',
        'with Location("Panel"):',
        f'    TB1 = Strip("TB1", {strip})',
        *(f'    LS{n} = LimitSwitch("LS{n}")' for n in tags),
        *(f'    R{n} = ControlRelay("R{n}").spare("contact")' for n in tags),
        'with Sheet("Feed"):',
        f"    with power(N): feed({feed})",
        *(['with Sheet("Loads"):'] if apart else []),
        f"    with power(P, ret={ret}):",
        *(f"        with wire(LS{n}.no): load(R{n})" for n in tags),
    ]
    return "\n".join(lines) + "\n"


def returns(built: BuiltProject, style: Style) -> tuple[set[str], list[str]]:
    """Return the names of the right rails, and the terminal on the line of each relay from R1 on.

    The function asserts that the pages have no fault, and that each
    terminal stands on the track of its relay.
    """
    for sheet in ladders(built):
        assert check(composed(built, sheet, style), built, sheet) == []
    drawn = package(built, style)
    assert {f.code for f in drawn.findings}.isdisjoint({"page-mismatch", "wire-not-drawn"})
    names: set[str] = set()
    passed: list[str] = []
    for page in drawn.pages:
        found: Grid = page.placed.grid
        coils = {g.track: g for g in found.glyphs if g.kind == "end" and g.device != "TB1"}
        right = [g for g in found.glyphs if coils and g.column > found.end]
        names |= {g.text for g in right if g.kind in ("rail", "return")}
        on = {g.track: g.text for g in right if g.kind == "derived"}
        assert on.keys() == coils.keys()
        passed += [on[track] for track in sorted(on)]
    return names, passed


def feeds(built: BuiltProject) -> list[str]:
    return [str(w.end) for w in built.wires if str(w.start) == "0vdc"]


BANK = "P=Bank(4), N=Bank(4)"
TEN = [f"TB1-{n}" for n in range(10)]


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize(
    ("text", "feed", "passed"),
    [
        (panel(BANK, "TB1.N", 3), "TB1:5", [5, 6, 7]),
        (panel(BANK, "TB1.N", 3, apart=True), "TB1:5", [5, 6, 7]),
        (panel(BANK, "TB1.N", 7), "TB1:5", [5, 6, 7, 8, 6, 7, 8]),
        (panel("N=Bank(4, wires=3)", "TB1.N", 8), "TB1:1", [1, 2, 3, 4, 1, 2, 3, 4]),
        (panel("N=Bank(5, wires=1)", "TB1.N", 4), "TB1:1", [2, 3, 4, 5]),
        (panel(BANK, "TB1.N", 2, feed="TB1[7]"), "TB1:7", [5, 6]),
        (panel(BANK, "TB1.N", 2, feed="TB1[5]"), "TB1:5", [5, 6]),
        (panel("N=Bank(4, wires=4)", "TB1[2]", 3), "TB1:1", [2, 2, 2]),
        (panel("T=Terminals(3, wires=4)", "TB1[2]", 3, feed="TB1[2]"), "TB1:2", [2, 2, 2]),
        # The comb leaves room for one wire on TB1-2 and on TB1-3.
        (panel("N=Bank(2), J=Comb(), M=Bank(2)", "TB1.N", 4), "TB1:1", [1, 2, 3, 4]),
    ],
    ids=[
        "a bank",
        "a bank that another sheet feeds",
        "a bank with two wires on most terminals",
        "a bank that the count goes round twice",
        "a bank with one wire on each terminal",
        "a feed at the third terminal",
        "a feed at the first terminal",
        "one terminal of a bank",
        "a separate terminal",
        "two banks that a comb joins",
    ],
)
def test_each_return_passes_its_own_terminal(
    tmp_path: Path, text: str, feed: str, passed: list[int], style: Style
) -> None:
    _, built = build_any(tmp_path, text)
    assert [f.code for f in built.findings if f.level == "error"] == []
    assert feeds(built) == [feed]
    assert returns(built, style) == ({"TB1 / 0vdc"}, [TEN[n] for n in passed])


def test_a_spare_terminal_takes_no_return(tmp_path: Path) -> None:
    text = panel("N=Bank(4)", "TB1.N", 3).replace("N=Bank(4))", "N=Bank(4)).spare(2)")
    _, built = build_any(tmp_path, text)
    assert returns(built, WAYS["us"])[1] == ["TB1-1", "TB1-3", "TB1-4"]


def test_the_lock_keeps_the_terminals_of_the_returns(tmp_path: Path) -> None:
    lock = '[terminals]\n"TB1:N 0vdc" = "5"\n"TB1:N R1:A2" = "6"\n"TB1:N R2:A2" = "6"\n'
    (tmp_path / "panel.ferrule.lock").write_text(lock, encoding="utf-8")
    _, built = build_any(tmp_path, panel(BANK, "TB1.N", 3))
    assert built.errors == []
    # R3 is not in the lock, so it takes the first terminal with no return.
    assert returns(built, WAYS["us"])[1] == ["TB1-6", "TB1-6", "TB1-5"]


def test_a_full_bank_shows_the_bank_on_the_line_of_the_last_return(tmp_path: Path) -> None:
    _, built = build_any(tmp_path, panel("N=Bank(2)", "TB1.N", 4))
    assert "strip-too-small" in {f.code for f in built.findings}
    names, passed = returns(built, WAYS["us"])
    assert names == {"TB1 / 0vdc"}
    assert passed == ["TB1-1", "TB1-2", "TB1-2", "TB1:N"]


# ── Pages broken by hand ──────────────────────────────────────────────


def broken(
    built: BuiltProject, page: Grid, cells: Mapping[tuple[int, int], Cell | None]
) -> set[str]:
    """Return the faults of *page* with *cells* in place of its cells of the same places.

    None takes the cell away.
    The stamper says again which wires run along each line.
    """

    def bare(cell: Cell) -> Cell:
        w, e = (port and replace(port, wires=()) for port in (cell.w, cell.e))
        east, south = (link and replace(link, wires=()) for link in (cell.east, cell.south))
        return replace(cell, w=w, e=e, east=east, south=south)

    (sheet,) = ladders(built)
    texts = [glyph.text for glyph in page.glyphs]
    open_cells = {at: bare(cell) for at, cell in {**page.cells, **cells}.items() if cell}
    stamped, _ = stamp(built, open_cells, texts.__getitem__, sheet.number)
    return {f"{f.kind} {f.text}" for f in check(replace(page, cells=stamped), built, sheet)}


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize(
    ("text", "passed"),
    [
        (panel("T=Terminals(3, wires=6)", "TB1[2]", 3, feed="TB1[2]"), [2, 2, 2]),
        (panel("N=Bank(2, wires=4)", "TB1.N", 5), [1, 2, 1, 2, 1]),
        (panel(BANK, "TB1.N", 3), [5, 6, 7]),
    ],
    ids=["a separate terminal", "a bank that the count goes round twice", "a bank"],
)
def test_a_return_that_skips_its_terminal_is_a_fault(
    tmp_path: Path, text: str, passed: list[int], style: Style
) -> None:
    _, built = build_any(tmp_path, text)
    (sheet,) = ladders(built)
    page = composed(built, sheet, style)
    assert broken(built, page, {}) == set()
    symbols = sorted(
        (g.track, g.column) for g in page.glyphs if g.kind == "derived" and g.column > page.end
    )
    assert len(symbols) == len(passed)
    for n, (at, terminal) in enumerate(zip(symbols, passed, strict=True), 1):
        line = replace(page.cells[at], token="wire", w=None, e=None, glyph=None)
        lost = f"undrawn TB1:{terminal}, the end of TB1:{terminal}>R{n}:A2"
        assert lost in broken(built, page, {at: line})


@pytest.mark.parametrize("way", ["us", "iec"])
def test_a_line_to_a_rail_keeps_off_the_symbol_of_a_strips_line(tmp_path: Path, way: str) -> None:
    """R3 returns to N through LS3 and the terminal that R2 has on the line of the strip."""
    text = panel("N=Bank(2)", "TB1.N", 2).replace(
        'with Sheet("Feed"):',
        '    LS3 = LimitSwitch("LS3")\n'
        '    R3 = ControlRelay("R3").pin(Return, And(LS3.no, TB1.N)).spare("contact")\n'
        'with Sheet("Feed"):',
    )
    _, built = build_any(tmp_path, f"{text}    with power(P, ret=N): load(R3)\n")
    (sheet,) = ladders(built)
    page = composed(built, sheet, WAYS[way])
    assert check(page, built, sheet) == []
    (far,) = [w.start for w in built.wires if w.end == PinId("LS3", "14")]
    assert far in [w.start for w in built.wires if w.end == PinId("R2", "A2")]
    assert f"{far} / 0vdc".replace(":", "-") in [g.text for g in page.glyphs]


TWO = {
    "two loads on one terminal": "P > N / with wire(LS1.no): load(R1) / with wire(LS2.no): load(R2)",
    "two rows at one load": "P > N / with wire(LS1.no): load(R1) / with wire(LS2.no): load(R1)",
    "a row in a block of the strip and one in a block of the rail": (
        "P > TB[1] / with wire(LS1.no): load(R1) / P > N / with wire(LS2.no): load(R1)"
    ),
}


@pytest.mark.parametrize("way", ["us", "iec"])
@pytest.mark.parametrize("rows", TWO.values(), ids=TWO)
def test_two_lines_to_a_rail_still_join_at_their_terminal(
    tmp_path: Path, rows: str, way: str
) -> None:
    pins = "\n".join(f"R{n}.pin(Return, TB[1])" for n in (1, 2) if f"R{n}" in rows)
    sheets = _sheets("N > N / feed(TB[1])", rows)
    text = _drawing("T=Terminals(3, wires=6)", f"{pins}\n{sheets}")
    _, built = build_any(tmp_path, text)
    sheet = ladders(built)[1]
    page = composed(built, sheet, WAYS[way])
    assert check(page, built, sheet) == []
    assert [g.text for g in page.glyphs if g.kind == "derived"].count("TB-1") <= 1
    assert [g.text for g in page.glyphs if g.text.startswith("TB-1 /")] == []


def test_two_returns_that_join_before_one_symbol_are_a_fault(tmp_path: Path) -> None:
    # The two rows of R1 share the return wire and the symbol, and R2 has a wire and a symbol.
    rows = "with wire(LS1.no): load(R1) / with wire(LS2.no): load(R1) / load(R2)"
    text = _drawing("T=Terminals(3, wires=6)", _sheets(f"N > N / feed(TB[1]) / P > TB[1] / {rows}"))
    _, built = build_any(tmp_path, text)
    (sheet,) = ladders(built)
    page = composed(built, sheet, WAYS["us"])
    assert broken(built, page, {}) == set()
    (top, column), (track, _) = sorted(
        (g.track, g.column) for g in page.glyphs if g.kind == "derived" and g.column > page.end
    )
    assert track == top + 2
    first, second, third = (page.cells[at, column - 1] for at in range(top, track + 1))
    rail = page.cells[top, column + 1]
    # R2's line runs up to the line of R1, and the line of the strip ends at the first row.
    cells: dict[tuple[int, int], Cell | None] = {
        (top + 1, column - 1): replace(second, sides="NSW", south=first.south),
        (track, column - 1): replace(third, sides="NW", east=None),
        (track, column): None,
        (top, column + 1): replace(rail, sides="NW", south=None),
        (top + 1, column + 1): None,
        (track, column + 1): None,
    }
    assert broken(built, page, cells) == {"misjoined 2 returns into one symbol of TB:1"}


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_two_rows_of_a_block_that_each_draw_their_one_terminal_are_a_fault(
    tmp_path: Path, style: Style
) -> None:
    # The page has a row at TB:2 and one at TB:3. In the other build both rows start at TB:2, so
    # the page with TB:2 in place of TB:3 draws a symbol for each of them.
    rows = " / ".join(f"with wire(LS{n}.no): load(R{n})" for n in range(1, 5))
    text = _drawing("N=Bank(4, wires=4)", _sheets(f"P > N / feed(TB.N) / TB.N > N / {rows}"))
    _, built = build_any(tmp_path, text)
    (sheet,) = ladders(built)
    page = composed(built, sheet, style)
    lock = "".join(f'"TB:N LS{n}:13" = "{to}"\n' for n, to in enumerate((1, 2, 2, 4), 1))
    (tmp_path / "panel.ferrule.lock").write_text(f"[terminals]\n{lock}", encoding="utf-8")
    _, shared = build_any(tmp_path, text)
    old, new = (WireId(TerminalId("TB", n), PinId("LS3", "13")) for n in ("3", "2"))
    cells: dict[tuple[int, int], Cell] = {}
    for at, cell in page.cells.items():
        port = cell.w
        if port is not None and port.pin == TerminalId("TB", "3"):
            cells[at] = replace(cell, w=replace(port, pin=TerminalId("TB", "2")))
        elif port is not None and port.wire == old:
            cells[at] = replace(cell, w=replace(port, wire=new))
    assert len(cells) == 2
    assert broken(shared, page, cells) == {"twice TB:2 drawn 2 times"}


# ── One load on two rows ──────────────────────────────────────────────


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize(
    ("strip", "ret", "first"),
    [("N=Bank(4)", "TB.N", "TB-1"), ("T=Terminals(3, wires=6)", "TB[1]", "TB-1")],
    ids=["a bank", "a separate terminal"],
)
def test_the_one_return_wire_of_two_rows_shows_its_terminal_once(
    tmp_path: Path, strip: str, ret: str, first: str, style: Style
) -> None:
    rows = "with wire(LS1.no): load(R1) / load(R2) / with wire(LS2.no): load(R1)"
    _, built = build_any(
        tmp_path, _drawing(strip, _sheets(f"N > N / feed({ret}) / P > {ret} / {rows}"))
    )
    (sheet,) = ladders(built)
    page = composed(built, sheet, style)
    assert check(page, built, sheet) == []
    shown = [g.text for g in page.glyphs if g.kind == "derived"]
    assert shown == [first, "TB-2" if ret == "TB.N" else first]


def test_a_return_wire_on_a_second_sheet_is_reported(tmp_path: Path) -> None:
    head = "P > TB[2] / with wire"
    sheets = _sheets(
        f"N > N / feed(TB[2]) / {head}(LS1.no): load(R1) / load(R2)",
        f"{head}(LS2.no): load(R1) / load(R3)",
    )
    _, built = build_any(tmp_path, _drawing("T=Terminals(3, wires=6)", sheets))
    grids = {sheet.number: composed(built, sheet, WAYS["us"]) for sheet in ladders(built)}
    assert sheet_faults(built, grids) == ["sheet 3 draws TB:2>R1:A2, which lists [2]"]
