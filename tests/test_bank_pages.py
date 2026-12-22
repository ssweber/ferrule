"""The check of a page lets a rail feed any terminal of a jumper bar.

The wire of a device has to end at its own terminal.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from itertools import combinations

import pytest
import test_shapes as shapes
from bank_shapes import BANKS, COMBS, SOURCES, _drawing, _sheets, fed_from, random_banks
from crossed import HYPOTHESIS, cross
from terminal_faults import BANK_COUNTS, BANK_FAULTS, Known, faults
from test_grid import lost_lines
from ways import STYLES

import ferrule
from ferrule.built import BuiltProject, BuiltSheet
from ferrule.grid.cells import Grid, Port
from ferrule.grid.mismatch import mismatches
from ferrule.grid.nets import check_pages
from ferrule.grid.page import package
from ferrule.grid.screws import Screws
from ferrule.grid.text import dump
from ferrule.ids import BankId, NodeId, PinId, TerminalId, WireId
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
# Three rows go through a bank of one terminal, so two of them find it full.
FULL = _drawing(
    "A=Bank(1)",
    _sheets(
        "P > N / with wire(LS1, TB.A, LS2): load(R1) / with wire(LS3, TB.A, LS4): load(R2)"
        " / with wire(LS5, TB.A, LS6): load(R3)"
    ),
)


def _built(text: str) -> BuiltProject:
    """Build the drawing *text*, which has no error."""
    built = ferrule.build(shapes._record(text))
    assert built.errors == []
    return built


def _pages(built: BuiltProject, style: str = "us") -> Iterator[tuple[BuiltSheet, Grid]]:
    """Yield each page of a drawing whose sheets take one page each, with its sheet."""
    sheets = {str(sheet.number): sheet for sheet in built.sheets}
    for page in package(built, STYLES[style]).pages:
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
    """The pages have only the faults of `BANK_FAULTS`, which names their issues."""
    issue, known = BANK_FAULTS.get(name, ("", []))
    assert faults(_built(DRAWINGS[name]), STYLES[style]) == known, issue


def test_each_drawing_with_a_known_fault_is_a_drawing() -> None:
    assert set(BANK_FAULTS) <= set(DRAWINGS)


def test_a_terminal_drawn_for_two_different_wires_is_a_fault_that_the_user_is_not_told() -> None:
    """How such a page should look is an open question of #304."""
    built = _built(random_banks(5))
    sheet, page = next(_pages(built))
    ports = [c.w for c in page.cells.values() if c.w and c.w.pin == TerminalId("TB", "2")]
    assert len(ports) == 2 and set(ports[0].wires).isdisjoint(ports[1].wires)
    assert ("twice", "TB:2 drawn 2 times") in faults(built, STYLES["us"])
    assert mismatches(built, sheet, [page]) == []


def _repeat_wires(page: Grid, pin: NodeId) -> tuple[Grid, tuple[WireId, ...]]:
    """Return *page* with the wires of the first symbol of *pin* on its second too, and those wires."""
    first, second = [at for at, c in page.cells.items() if c.w and c.w.pin == pin]
    one, two = page.cells[first].w, page.cells[second].w
    assert one is not None and two is not None and one.wires
    port = replace(two, wires=tuple(sorted({*one.wires, *two.wires}, key=str)))
    return replace(
        page, cells={**page.cells, second: replace(page.cells[second], w=port)}
    ), one.wires


@pytest.mark.parametrize(
    ("text", "pin"),
    [
        pytest.param(random_banks(5), TerminalId("TB", "2"), id="a terminal"),
        pytest.param(FULL, BankId("TB", "A"), id="a full bank"),
    ],
)
def test_the_user_is_told_of_each_wire_whose_end_two_symbols_draw(text: str, pin: NodeId) -> None:
    built = _built(text)
    sheet, page = next(_pages(built))
    wrong, wires = _repeat_wires(page, pin)
    twice = [f for f in check_pages([wrong], built, sheet) if f.kind == "twice"]
    assert [f.wire for f in twice] == sorted(wires, key=str)
    (told,) = mismatches(built, sheet, [wrong])
    assert told.code == "page-mismatch"
    assert told.message.count(f"{pin} is drawn more than once for ") == len(wires)


@pytest.mark.parametrize("style", sorted(STYLES))
def test_each_row_through_a_full_bank_draws_a_terminal_of_its_own(style: str) -> None:
    built = _built(FULL)
    assert "strip-too-small" in {f.code for f in built.findings}
    (sheet,) = built.sheets
    page = package(built, STYLES[style]).page("2").placed.grid
    symbols = [
        c.w.pin for c in page.cells.values() if c.token == "screw" and c.w and c.w.pin is not None
    ]
    assert sorted(map(str, symbols)) == ["TB:1", "TB:A", "TB:A"]
    assert check_pages([page], built, sheet) == []


@pytest.mark.parametrize("style", sorted(STYLES))
def test_a_return_stub_can_name_a_terminal_drawn_on_the_sheet(style: str) -> None:
    rows = "N > P / feed(TB[1]) / P > N / with wire(PX1): load(R1) / PX1.pin(Return, TB[1])"
    built = _built(_drawing("T=Terminals(1, wires=4)", _sheets(rows)))
    (sheet,) = built.sheets
    page = package(built, STYLES[style]).page("2").placed.grid
    pin = TerminalId("TB", "1")
    assert any(c.token == "screw" and c.w and c.w.pin == pin for c in page.cells.values())
    assert any(pin in stub.to.names for stub in page.stubs)
    assert check_pages([page], built, sheet) == []


@pytest.mark.parametrize(
    "first", [0, *(pytest.param(n, marks=HYPOTHESIS) for n in range(50, 1000, 50))]
)
def test_the_pages_of_a_random_bank_match_the_wiring(first: int) -> None:
    """The batch has the known faults of `BANK_COUNTS`, and no fault of another kind."""
    counts: Counter[str] = Counter()
    lines: list[str] = []
    for seed in range(first, first + 50):
        built = ferrule.build(shapes._record(random_banks(seed)))
        for kind, text in faults(built, STYLES["us"]):
            if kind == "unlisted":
                # A feed draws the bank in place of a terminal (#245). Only seed
                # 113 loses a wire at a switch on the bar (#298).
                assert text in {f"P>TB:{n} at TB:A" for n in (1, 2, 3)} or (
                    seed == 113 and text == "TB:2>LS15:13 at LS15:13"
                ), (seed, text)
            else:
                known = {
                    "twice": r"TB:\d+ drawn \d+ times",
                    "unplaced": r"TB:[A-Z]+",
                    "barless": r"the line from TB:\w+ to TB:\w+",
                }
                assert kind in known and re.fullmatch(known[kind], text), (seed, kind, text)
            counts[kind] += 1
            lines.append(f"{seed} {kind} {text}")
    digest = hashlib.sha256("\n".join(sorted(lines)).encode()).hexdigest()[:8]
    kinds = ("twice", "unlisted", "unplaced", "barless")
    found = (*(counts[kind] for kind in kinds), digest)
    assert found == BANK_COUNTS[first], "\n".join(lines)


@pytest.mark.parametrize(
    ("name", "tapped"),
    [
        ("two rows that name one terminal after the rail", "2"),
        ("a row and a feed that bring one wire into a terminal", "2"),
        ("a feed above a row that brings its wire into the terminal", ""),
        ("two feeds of one terminal", ""),
        ("a row whose header is a terminal that a row above draws", "2"),
        ("an Or whose branches start at a terminal that a row above draws", "2"),
        ("an Or whose branches are terminals that rows above draw", "2 3"),
        ("two branches of an Or that start at one terminal", "2"),
        ("two branches of an Or and a row that start at one terminal", "2"),
        ("two rows that run through two terminals", "3"),
        ("two rows whose header is a group of a terminal", "2"),
    ],
)
def test_a_terminal_that_several_items_bring_one_wire_into_is_drawn_once(
    name: str, tapped: str
) -> None:
    """Issue #296: one cell draws each terminal, and each later row taps off the line just after it.

    *tapped* lists the terminals that a later row taps off. The tap is a
    dot on the line right of the terminal's cell, with a lane down from
    it. A load, a sense or a feed draws no terminal that a header draws,
    and no tap.
    """
    built = _built(DRAWINGS[f"bank, {name}"])
    ((_, page),) = _pages(built)
    for number in {"2", *tapped.split()}:
        terminal = TerminalId("TB", number)
        (at,) = [
            at
            for at, cell in page.cells.items()
            if cell.token == "screw" and cell.w is not None and cell.w.pin == terminal
        ]
        if number not in tapped.split():
            continue
        track, column = at
        column += 1
        while (cell := page.cells.get((track, column))) is not None and cell.sides == "EW":
            column += 1
        assert cell is not None, f"TB:{number}: no line right of the cell"
        assert cell.token == "wire", f"TB:{number}: no dot right of the cell"
        assert len(cell.sides) >= 3, f"TB:{number}: no dot right of the cell"
        assert "S" in cell.sides, f"TB:{number}: no lane down from the dot"
        below = page.cells.get((track + 1, column))
        assert below is not None, f"TB:{number}: no lane down from the dot"
        assert "N" in below.sides, f"TB:{number}: no lane down from the dot"


def test_a_block_that_draws_nothing_takes_no_track() -> None:
    """A block whose only feed names a terminal that a block above feeds draws no name of its `ret=` rail."""
    built = _built(DRAWINGS["bank, two feeds of one terminal"])
    ((_, page),) = _pages(built)
    names = [glyph for glyph in page.glyphs if glyph.text == "N"]
    assert len(names) == 1, names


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


def test_a_device_drawn_at_another_terminal_of_the_bar_is_strayed_and_not_false() -> None:
    """Sheet B draws the line from P to LS3 through TB:2, and TB:4 is on the same bar.

    The row names TB:2, so the sheet still asks for its cell. No wire of the
    sheet ends at TB:4, so its symbol is "unplaced".
    """
    built = _built(_TWO_BANKS)
    (_, (sheet, page)) = _pages(built)
    moved = _to(page, TerminalId("TB", "2"), TerminalId("TB", "4"))
    assert [(f.kind, f.text) for f in check_pages([moved], built, sheet)] == [
        ("undrawn", "TB:2"),
        ("strayed", "TB:2>LS3:13"),
        ("unplaced", "TB:4"),
    ]


def test_a_line_to_a_terminal_of_another_bank_is_false() -> None:
    """P feeds TB:5 too, but no wire joins its bar to LS3."""
    built = _built(_TWO_BANKS)
    (_, (sheet, page)) = _pages(built)
    wrong = _to(page, TerminalId("TB", "2"), TerminalId("TB", "5"))
    assert "false" in {fault.kind for fault in check_pages([wrong], built, sheet)}


def test_a_comb_makes_two_banks_one_bar() -> None:
    """The same two banks with a comb between them make the line to TB:5 "strayed" and not "false".

    The sheet still asks for the cell of TB:2. The bar into TB:2 starts at
    TB:1, so the sheet places TB:1 too. No wire of the sheet ends at TB:5,
    so its symbol is "unplaced".
    """
    text = _TWO_BANKS.replace("A=Bank(4), B", "A=Bank(4), J=Comb(), B")
    built = _built(text)
    (_, (sheet, page)) = _pages(built)
    drawn = {c.w.pin for c in page.cells.values() if c.w and isinstance(c.w.pin, TerminalId)}
    (pin,) = drawn
    for number, more in (("1", []), ("5", [("unplaced", "TB:5")])):
        moved = _to(page, pin, TerminalId("TB", number))
        faults = check_pages([moved], built, sheet)
        assert [(f.kind, f.text) for f in faults] == [
            ("undrawn", str(pin)),
            ("strayed", "TB:2>LS3:13"),
            *more,
        ]


def test_a_symbol_of_a_bank_that_no_wire_ends_at_is_unplaced() -> None:
    """The line through a symbol of the bank TB:A does not stand for the line through TB:2.

    Before #285, a drawing with a bank on a ZIPLink module drew such a symbol,
    `ZL1:N`, beside `ZL1-13`.
    """
    built = _built(_TWO_BANKS)
    (_, (sheet, page)) = _pages(built)
    wrong = _to(page, TerminalId("TB", "2"), BankId("TB", "A"))
    assert [(f.kind, f.text) for f in check_pages([wrong], built, sheet)] == [
        ("undrawn", "TB:2"),
        ("strayed", "TB:2>LS3:13"),
        ("unplaced", "TB:A"),
    ]
    (warning,) = mismatches(built, sheet, [wrong])
    assert warning.message.endswith(
        "TB:2 is not drawn; TB:A is drawn as a terminal, but no wire of this sheet ends at it"
    )


def _sheet(built: BuiltProject, title: str) -> tuple[BuiltSheet, Grid]:
    """Return the sheet with *title* and its one page."""
    ((sheet, page),) = [each for each in _pages(built) if each[1].title == title]
    return sheet, page


def _bar_faults(pages: list[Grid], built: BuiltProject, sheet: BuiltSheet) -> list[Known]:
    """Return the faults of *pages* that tell the terminals of a jumper bar apart."""
    found = check_pages(pages, built, sheet)
    return [(f.kind, f.text) for f in found if f.kind in ("strayed", "barless")]


@pytest.mark.parametrize(
    ("text", "title"),
    [
        # P lands on TB:6, and its rail runs into TB-7 too.
        pytest.param(random_banks(87), "B", id="a rail into the next terminal"),
        # P lands on TB:2, and the sheet draws rows at TB-2 and TB-6.
        pytest.param(random_banks(3), "B", id="a rail into a later terminal"),
        # The name of X stands for TB:1, which only sheet A draws.
        pytest.param(
            _drawing(
                "A=Bank(4)",
                _sheets(
                    "P > N / with wire(TB[1]) as X: load(R9)",
                    "X > N / with wire(LS1): load(R2)",
                ),
            ),
            "B",
            id="a name for a terminal of another sheet",
        ),
        pytest.param(
            BANKS["bank, rows that each bring a switched line to a terminal"],
            "A",
            id="two switched lines that feed one bar",
        ),
    ],
)
def test_a_line_from_what_feeds_a_bar_is_right_at_each_terminal(text: str, title: str) -> None:
    built = _built(text)
    sheet, page = _sheet(built, title)
    assert _bar_faults([page], built, sheet) == []


# Rows that use the bar at another terminal than the one that the wire from P lands on.
FED = {
    "two rows, each at a terminal of its own": (
        "P > N / with wire(TB[2], LS1): load(R1)",
        "P > N / with wire(TB[1], LS3): load(R3) / with wire(TB[3], LS4): load(R4)",
    ),
    "two rows at a terminal that the bar feeds": (
        "P > N / with wire(TB[2], LS1): load(R1)",
        "P > N / with wire(TB.A, LS3): load(R3) / with wire(TB.A, LS4): load(R4)",
    ),
    "a row below a block that starts at the terminal of the wire": (
        "P > N / with wire(TB[2], LS1): load(R1)",
        "TB[2] > N / load(R2) / P > N / with wire(TB.A, LS3): load(R3) / load(R4)",
    ),
    "one sheet": (
        "P > N / with wire(TB[2], LS1): load(R1)"
        " / TB[2] > N / load(R2) / P > N / with wire(TB[3], LS3): load(R3)",
    ),
}


@pytest.mark.parametrize(
    ("name", "source", "style"),
    cross({name: name for name in FED}, {each: each for each in SOURCES}, {s: s for s in STYLES}),
)
def test_whatever_stands_at_the_head_may_enter_any_terminal_of_the_bar(
    name: str, source: str, style: str
) -> None:
    """The page of each source has no fault, and each device moved to TB:6 is "strayed"."""
    built = _built(fed_from(source, _drawing("A=Bank(6)", _sheets(*FED[name]))))
    moved = 0
    for sheet, page in _pages(built, style):
        assert _bar_faults([page], built, sheet) == [], dump(page)
        for wire in built.wires:
            if wire.sheet != sheet.number or not str(wire.end).startswith("LS"):
                continue
            wrong = _to(page, wire.start, TerminalId("TB", "6"))
            assert ("strayed", str(wire.id)) in _bar_faults([wrong], built, sheet)
            moved += 1
    assert moved >= 2


@pytest.mark.parametrize(
    ("first", "source", "style"),
    cross(
        [
            pytest.param(n, id=str(n), marks=[HYPOTHESIS] if n >= 20 else [])
            for n in range(0, 40, 5)
        ],
        {each: each for each in SOURCES if each != "a rail"},
        {s: s for s in ("us", "iec")},
    ),
)
def test_a_random_bank_gets_the_faults_of_a_rail_from_each_source(
    first: int, source: str, style: str
) -> None:
    """The faults are those of the page with a rail, unless a block starts at a terminal of the bar.

    From a rail, such a block starts at a name, such as "TB-1 / P". When the
    point of P has no name to print, the block starts at the symbol of the
    terminal, and a line from there can be "barless".
    """
    compared = 0
    for seed in range(first, first + 5):
        text = random_banks(seed)
        own = {part[0] for part in text.split('with Sheet("')[1:] if "power(TB" in part}
        found: list[set[tuple[str, bool, str, str]]] = []
        for each in ("a rail", source):
            built = ferrule.build(shapes._record(fed_from(each, text)))
            if built.errors:
                break
            # A cut can put a sheet on several pages, and not at the same place for each source.
            pages = package(built, STYLES[style]).pages
            found.append(
                {
                    (str(sheet.title), sheet.title in own, *fault)
                    for sheet in built.sheets
                    if sheet.title != "F"
                    for fault in _bar_faults(
                        [page.placed.grid for page in pages if page.number == sheet.number],
                        built,
                        sheet,
                    )
                }
            )
        if len(found) < 2:
            continue
        rail, other = found
        assert rail <= other, seed
        assert {fault[1:3] for fault in other - rail} <= {(True, "barless")}, seed
        compared += 1
    assert compared


@pytest.mark.parametrize("style", ["us", "iec"])
@pytest.mark.parametrize("place", ["TT[1]", "TU[1]", "HR.BN"])
def test_a_place_that_two_sheets_use_may_reach_the_bar_at_any_terminal(
    place: str, style: str
) -> None:
    """The wire from *place* lands on TB:1, and sheet B draws it at TB:2, which its row uses.

    TT:1 is a terminal of no bank, TU:1 one of a bank, and HR.BN a core.
    """
    text = _drawing(
        "A=Bank(6)",
        _sheets(
            f"P > N / with wire({place}, TB[1], LS1): load(R1)",
            f"P > N / with wire({place}, TB.A, LS2): load(R2)",
        ),
    )
    strips = '    TT = Strip("TT", T=Terminals(8, wires=4))\n    TU = Strip("TU", A=Bank(4))\n'
    cable = (
        'HR = Cable("CBL1", "Run", cores=["BN", "BU"], '
        'ends=(Location("Panel"), Location("Field")))\n'
    )
    text = text.replace("    TB = Strip(", strips + "    TB = Strip(", 1)
    text = text.replace('with Location("Main"):', cable + 'with Location("Main"):', 1)
    built = _built(text)
    assert any(
        str(wire.end) == "TB:1" and str(wire.start)[:2] in ("TT", "TU", "CB")
        for wire in built.wires
    )
    for sheet, page in _pages(built, style):
        assert "strayed" not in {kind for kind, *_ in _bar_faults([page], built, sheet)}, dump(page)


def test_a_device_in_a_row_must_reach_the_terminal_of_its_wire() -> None:
    """The page draws TB:3 in place of TB:2. The line from LS9 is wrong, and one from P is not."""
    for row, wires in (
        ("with wire(TB[2], LS1): load(R1)", ["TB:2>LS1:13"]),
        ("with wire(LS9, TB[2], LS1): load(R1)", ["LS9:14>TB:2", "TB:2>LS1:13"]),
    ):
        built = _built(_drawing("A=Bank(4)", _sheets(f"P > N / {row}")))
        ((sheet, page),) = _pages(built)
        wrong = _to(page, TerminalId("TB", "2"), TerminalId("TB", "3"))
        assert _bar_faults([wrong], built, sheet) == [("strayed", wire) for wire in wires]


def test_a_line_past_a_terminal_that_no_page_of_the_sheet_draws_is_barless() -> None:
    """The line from TB:1 to TB:4 passes TB:2 and TB:3, which only another sheet draws.

    How the page should show such a bar is question (b) of #304, so the
    user is not told.
    """
    built = _built(random_banks(87))
    sheet, page = _sheet(built, "A")
    assert _bar_faults([page], built, sheet) == [("barless", "the line from TB:1 to TB:4")]
    assert mismatches(built, sheet, [page]) == []


def test_an_arrow_on_a_line_between_two_terminals_feeds_neither() -> None:
    """The arrow of X leaves the line from TB:1 to TB:3, which passes TB:2 of sheet B."""
    rows = "P > N / with wire(TB[1]) as X: /     with wire(TB.A, LS1): load(R1)"
    built = _built(
        _drawing("A=Bank(4)", _sheets(rows, "TB[2] > N / load(R2) / load(R4) / X > N / load(R3)"))
    )
    sheet, page = _sheet(built, "A")
    assert "arrow" in {cell.token for cell in page.cells.values()}
    assert _bar_faults([page], built, sheet) == [("barless", "the line from TB:1 to TB:3")]


@pytest.mark.parametrize(("number", "strayed"), [("2", False), ("1", True)])
def test_a_name_that_gives_another_terminal_of_the_bar_does_not_stand_for_the_device_s_terminal(
    number: str, strayed: bool
) -> None:
    """The wire of LS3 starts at TB:2, and a name in the place of that symbol gives the terminal."""
    built = _built(_TWO_BANKS)
    sheet, page = _sheet(built, "B")
    cells = {
        at: replace(
            cell, token="name", w=Port(None, cell.w.point, names=(TerminalId("TB", number),))
        )
        if cell.w is not None and cell.w.pin == TerminalId("TB", "2")
        else cell
        for at, cell in page.cells.items()
    }
    found = _bar_faults([replace(page, cells=cells)], built, sheet)
    assert found == ([("strayed", "TB:2>LS3:13")] if strayed else [])


@pytest.mark.parametrize("name", sorted(DRAWINGS))
def test_the_check_reports_two_terminals_of_a_bar_that_change_places(name: str) -> None:
    built = _built(DRAWINGS[name])
    screws = Screws(built)
    for sheet, page in _pages(built):
        before = Counter(check_pages([page], built, sheet))
        drawn = {c.w.pin for c in page.cells.values() if c.w and c.w.pin in screws.bank_of}
        for one, two in combinations(sorted(filter(None, drawn)), 2):
            if screws.one(one) != screws.one(two):
                continue
            aside = PinId("X", "X")
            wrong = _to(_to(_to(page, one, aside), two, one), aside, two)
            assert Counter(check_pages([wrong], built, sheet)) - before, (sheet.title, one, two)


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
