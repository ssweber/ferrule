"""The check of a page lets a rail feed any terminal of a jumper bar.

The wire of a device has to end at its own terminal.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import replace
from itertools import combinations

import probes
import pytest
import test_shapes as shapes
from bank_shapes import (
    BANKS,
    CARDS,
    CHASING,
    COMBS,
    SOURCES,
    SWITCHES,
    WRONG,
    _drawing,
    _sheets,
    fed_from,
    random_ahead,
    random_banks,
    random_errors,
    random_sheets,
)
from crossed import HYPOTHESIS, cross
from terminal_faults import (
    BANK_FAULTS,
    SHEET_COUNTS,
    faults,
)
from test_grid import erased, holes, lost_lines, without
from test_locations import boxes
from test_resolve import reverse
from ways import STYLES, WAYS

import ferrule
from ferrule.built import (
    BuiltBankRef,
    BuiltEnd,
    BuiltPower,
    BuiltProject,
    BuiltRow,
    BuiltSheet,
    part_refs,
    row_refs,
)
from ferrule.grid import compose
from ferrule.grid.cells import SIDES, Grid, Port
from ferrule.grid.mismatch import mismatches
from ferrule.grid.nets import check_pages, stretches
from ferrule.grid.page import package
from ferrule.grid.screws import Screws
from ferrule.grid.sheet import composed
from ferrule.grid.text import dump
from ferrule.ids import BankId, NodeId, PinId, RailId, TerminalId, WireId
from ferrule.style import PRESETS

# Drawings in which a row enters a bank past its feed in a way of its own.
PAST = {
    "a row and an Or that starts at a terminal": _drawing(
        "A=Bank(8)",
        _sheets(
            "P > N / with wire(TB.A, LS1.no): load(R1) / with wire(Or(And(TB.A, LS2.no), LS3.no)): load(R2)"
        ),
    ),
    # The row draws the wire between the banks, so the page leaves out the block of the feed.
    "a row through two banks, below the block that joins them": _drawing(
        "A=Bank(4), B=Bank(4)",
        _sheets(
            "P > N / feed(TB.A) / TB.A > N / feed(TB.B)"
            " / P > N / with wire(TB.A, TB.B, LS1.no): load(R1)"
        ),
    ),
    # TC feeds one terminal of TB, and P has no wire to TB.
    "a block from a bank of another strip inside a block from the rail": _drawing(
        "A=Bank(8)",
        _sheets(
            "P > N / feed(TC.A) / TC.A > N / feed(TB.A)",
            "P > N / with power(TB[1], ret=N): /     with wire(TB[2], LS1.no): load(R1)"
            " /     load(R2) / load(R3)",
        ),
    ).replace("    TB = ", '    TC = Strip("TC", A=Bank(8))\n    TB = '),
    "two rows behind one switch": _drawing(
        "A=Bank(8)",
        _sheets(
            "P > N / with wire(LS9.no):"
            " /     with wire(TB.A, LS1.no): load(R1)"
            " /     with wire(Or(And(TB.A, LS2.no), LS3.no)): load(R2)"
        ),
    ),
    "a comb, and a block that a row of the other bank is in": _drawing(
        "A=Bank(5), J=Comb(), B=Bank(8)",
        _sheets("P > N / feed(TB.A) / TB.B > N / with wire(TB[4], LS1.no): load(R1) / load(R2)"),
    ),
}
DRAWINGS = {**BANKS, **COMBS, **PAST}
# Two rows bring TB:1 a wire each: the first from P, and the second from TB:3.
TWO_WIRES = _drawing(
    "A=Bank(6)",
    _sheets(
        "P > N / with wire(TB[1], LS1.no): load(R1) / with wire(TB[3], TB[1], LS2.no): load(R2)"
    ),
)
# The bank of TC feeds the bank of TB. The wire from TC lands on TB:2, and LS3 uses TB:1.
TWO_STRIPS = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    TC, TD = Strip("TC", A=Bank(4)), Strip("TD", A=Bank(4))
    TB = Strip("TB", A=Bank(6))
    LS1, LS3 = LimitSwitch("LS1"), LimitSwitch("LS3")
    R1, R2, R3 = [ControlRelay(f"R{n}").spare("contact") for n in (1, 2, 3)]
with Sheet("A"):
    with power(P, ret=N):
        feed(TC.A)
        feed(TD.A)
    with power(TC.A, ret=N):
        with wire(TB[2], LS1.no): load(R1)
with Sheet("B"):
    with power(TB[2], ret=N): load(R2)
    with power(TC.A, ret=N):
        with wire(TB.A, LS3.no): load(R3)
"""
# Three rows go through a bank of one terminal, so two of them find it full.
FULL = _drawing(
    "A=Bank(1)",
    _sheets(
        "P > N / with wire(LS1.no, TB.A, LS2.no): load(R1) / with wire(LS3.no, TB.A, LS4.no): load(R2)"
        " / with wire(LS5.no, TB.A, LS6.no): load(R3)"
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


@pytest.mark.parametrize("style", ["us", "iec"])
@pytest.mark.parametrize("turned", [False, True])
def test_a_bank_that_a_bank_of_another_strip_feeds_matches_the_wiring(
    turned: bool, style: str
) -> None:
    project = shapes._record(TWO_STRIPS)
    built = ferrule.build(reverse(project) if turned else project)
    assert built.errors == []
    assert faults(built, STYLES[style]) == []


@pytest.mark.parametrize("style", ["us", "iec"])
@pytest.mark.parametrize("wrong", [BankId("TD", "A"), RailId("P")])
def test_a_line_into_a_bank_from_a_place_that_does_not_feed_it_is_false(
    wrong: NodeId, style: str
) -> None:
    """P feeds TC and TD. Only TC feeds TB."""
    built = _built(TWO_STRIPS)
    bank = BankId("TC", "A")
    *_, (sheet, page) = _pages(built, style)
    ((at, cell),) = [(a, c) for a, c in page.cells.items() if c.w and bank in c.w.names]
    assert cell.w is not None
    names = tuple(wrong if name == bank else name for name in cell.w.names)
    cells = {**page.cells, at: replace(cell, w=replace(cell.w, names=names))}
    # The check reads the text too, so the name has to say the wrong place there as well.
    text = f"{wrong.tag} / P" if isinstance(wrong, BankId) else "P"
    glyphs = tuple(replace(g, text=text) if g.text == "TC / P" else g for g in page.glyphs)
    assert glyphs != page.glyphs
    (told,) = mismatches(built, sheet, [replace(page, cells=cells, glyphs=glyphs)])
    assert "TB:1 runs to no other pin" in told.message


@pytest.mark.parametrize("style", ["us", "iec"])
@pytest.mark.parametrize(
    ("name", "pins"),
    [
        ("a comb, and a block of another sheet from the bank that feeds a row", ["2", "5"]),
        ("a comb, and rows of another sheet from its other bank", ["2", "5"]),
        ("a comb, and blocks of two sheets from one terminal", ["5", "3"]),
    ],
)
def test_the_sheet_that_names_the_ends_of_a_wire_along_a_bar_has_to_draw_them(
    name: str, pins: list[str], style: str
) -> None:
    """A row of sheet B runs along the bar and counts on the wire. Only sheet A names both ends."""
    built = _built(BANKS[f"bank, {name}"])
    sheet, page = next(_pages(built, style))
    assert sheet.title == "A"
    for number in pins:
        (at,) = [a for a, c in page.cells.items() if c.w and c.w.pin == TerminalId("TB", number)]
        index = page.cells[at].glyph
        assert index is not None
        (told,) = mismatches(built, sheet, [without(page, index)])
        assert f"TB:{number}" in told.message


@pytest.mark.parametrize("style", ["us", "iec"])
@pytest.mark.parametrize(
    ("name", "right", "wrong"),
    [
        ("a comb, and a block of another sheet from the bank that feeds a row", "2", "1"),
        ("a comb, and a block of another sheet from the bank that feeds a row", "2", "4"),
        ("a comb, and blocks of two sheets from one terminal", "5", "2"),
        ("a comb, and blocks of two sheets from one terminal", "5", "4"),
    ],
)
def test_a_line_at_another_terminal_of_the_bar_is_a_fault(
    name: str, right: str, wrong: str, style: str
) -> None:
    """The other sheet names the terminal too, and it doesn't draw it for this one."""
    built = _built(BANKS[f"bank, {name}"])
    sheet, page = next(_pages(built, style))
    cells = {
        at: replace(cell, w=replace(cell.w, pin=TerminalId("TB", wrong)))
        if cell.w and cell.token == "screw" and cell.w.pin == TerminalId("TB", right)
        else cell
        for at, cell in page.cells.items()
    }
    assert cells != page.cells
    (told,) = mismatches(built, sheet, [replace(page, cells=cells)])
    assert f"TB:{right}" in told.message


def test_each_drawing_with_a_known_fault_is_a_drawing() -> None:
    assert set(BANK_FAULTS) <= set(DRAWINGS)


def test_each_row_that_brings_a_wire_of_its_own_shows_the_terminal() -> None:
    """The first row brings TB:1 the wire from P, and the second the wire from TB:3."""
    built = _built(TWO_WIRES)
    _, page = next(_pages(built))
    ports = [c.w for c in page.cells.values() if c.w and c.w.pin == TerminalId("TB", "1")]
    assert len(ports) == 2 and set(ports[0].wires).isdisjoint(ports[1].wires)
    assert faults(built, STYLES["us"]) == []


def test_a_second_symbol_of_a_row_that_brings_no_wire_is_a_fault() -> None:
    """The second row takes the wire to LS2 from TB:1, so it has to share the symbol of the first."""
    built = _built(TWO_WIRES)
    sheet, page = next(_pages(built))
    _, at = [at for at, c in page.cells.items() if c.w and c.w.pin == TerminalId("TB", "1")]
    port = page.cells[at].w
    assert port is not None and port.wire is not None
    out = tuple(wire for wire in port.wires if wire != port.wire)
    assert out
    cell = replace(page.cells[at], w=replace(port, wire=None, wires=out))
    wrong = replace(page, cells={**page.cells, at: cell})
    twice = [f for f in check_pages([wrong], built, sheet) if f.kind == "twice"]
    assert [(f.text, f.wire) for f in twice] == [("TB:1 drawn 2 times", None)]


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
        pytest.param(TWO_WIRES, TerminalId("TB", "1"), id="a terminal"),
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


def test_the_user_is_told_of_a_wire_that_the_symbols_of_a_feed_and_a_row_both_draw() -> None:
    """The feed of TB:2 draws the wire from LS4. Here the row that goes on from TB:2 claims it too."""
    built = _built(BANKS["bank, three rows of a bank, below a feed through a switch"])
    ((sheet, page),) = _pages(built)
    pin = TerminalId("TB", "2")
    ports = {
        cell.sides: (at, cell) for at, cell in page.cells.items() if cell.w and cell.w.pin == pin
    }
    end, (at, row) = ports.pop("W")[1], *ports.values()
    assert end.w is not None and row.w is not None and end.w.wire is not None
    port = replace(row.w, wire=end.w.wire)
    wrong = replace(page, cells={**page.cells, at: replace(row, w=port)})
    twice = [f.wire for f in check_pages([wrong], built, sheet) if f.kind == "twice"]
    assert twice == [end.w.wire]
    (told,) = mismatches(built, sheet, [wrong])
    assert f"{pin} is drawn more than once for " in told.message


def test_the_user_is_told_when_only_a_feed_draws_the_terminal_that_a_branch_goes_on_from() -> None:
    built = _built(BANKS["bank, a last branch that is the terminal at the head of the block"])
    ((sheet, page),) = _pages(built)
    pin = TerminalId("TB", "1")
    glyphs = {
        page.glyphs[cell.glyph].kind: cell.glyph
        for cell in page.cells.values()
        if cell.glyph is not None and cell.w and cell.w.pin == pin
    }
    assert set(glyphs) == {"end", "terminal"}
    (told,) = mismatches(built, sheet, [without(page, glyphs["terminal"])])
    assert f"no line leads on from {pin}" in told.message


@pytest.mark.parametrize("kind", ["end", "terminal"])
def test_the_user_is_told_of_each_symbol_of_a_full_bank_that_is_lost(kind: str) -> None:
    """The row brings the bank a wire. Each of the feeds stands for another terminal."""
    rows = (
        "P > N / with wire(TB[1], LS1.no): load(R1) / TB[1] > N / feed(TB.A) / feed(TB.A)"
        " / with wire(TB.A, LS2.no): load(R2)"
    )
    built = _built(_drawing("A=Bank(1, wires=1)", _sheets(rows)))
    ((sheet, page),) = _pages(built)
    assert mismatches(built, sheet, [page]) == []
    lost = [
        cell.glyph
        for cell in page.cells.values()
        if cell.glyph is not None and page.glyphs[cell.glyph].kind == kind
        if cell.w and cell.w.pin == BankId("TB", "A")
    ]
    assert lost
    for glyph in lost:
        (told,) = mismatches(built, sheet, [without(page, glyph)])
        assert "TB.A is not drawn in every place where a row names it" in told.message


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
    # In seed 135 the first row of the block at TB[2] names TB[2] again, and the page shows both.
    known = {135: [("twice", "TB:2 drawn 2 times")]}
    for seed in range(first, first + 50):
        built = ferrule.build(shapes._record(random_banks(seed)))
        assert faults(built, STYLES["us"]) == known.get(seed, []), seed


@pytest.mark.parametrize(
    "first", [0, *(pytest.param(n, marks=HYPOTHESIS) for n in range(50, 1000, 50))]
)
def test_the_pages_of_random_rows_through_terminals_have_only_known_faults(first: int) -> None:
    """The batch has the faults of `SHEET_COUNTS`, which names their issues."""
    lines = [
        f"{seed} {kind} {text}"
        for seed in range(first, first + 50)
        for kind, text in faults(ferrule.build(shapes._record(random_sheets(seed))), STYLES["us"])
    ]
    counts = Counter(line.split()[1] for line in lines)
    digest = hashlib.sha256("\n".join(sorted(lines)).encode()).hexdigest()[:8]
    assert (dict(counts), digest) == SHEET_COUNTS[first], "\n".join(lines)


@pytest.mark.parametrize("style", ["us", "iec"])
@pytest.mark.parametrize(
    "first", [0, *(pytest.param(n, marks=HYPOTHESIS) for n in range(25, 300, 25))]
)
def test_the_pages_of_random_rows_after_a_switch_match_the_wiring(first: int, style: str) -> None:
    for seed in range(first, first + 25):
        assert faults(_built(random_ahead(seed)), STYLES[style]) == [], seed


@pytest.mark.parametrize("style", ["us", "iec"])
def test_the_name_of_a_bank_gives_no_terminal_that_the_sheet_does_not_show(style: str) -> None:
    """Sheet A brings the wire to TB:1, and sheet B draws only TB:2 and TB:3."""
    first = "P > N / with wire(LS9.no, TB[1]): load(R9)"
    bank = "TB.A > N / with wire(TB[3], LS1.no): load(R1)"
    built = _built(
        _drawing(
            "A=Bank(6)",
            _sheets(first, f"{bank} / TB[2] > N / with wire(TB[3], LS2.no): load(R2)"),
        )
    )
    *_, (_, page) = _pages(built, style)
    assert [g.text for g in page.glyphs if g.kind == "rail" and "TB" in g.text] == ["TB / 1"]
    assert faults(built, STYLES[style]) == []


@pytest.mark.parametrize(
    "name",
    [
        "bank, a last branch that is the terminal before the Or",
        "bank, a last branch that is the terminal before the Or, on terminals of no bank",
        "bank, a last branch of three that is the terminal before the Or",
    ],
)
def test_a_branch_that_is_only_the_terminal_before_the_or_draws_a_line_around_the_others(
    name: str,
) -> None:
    """The check of a page reports no fault when such a branch on a bar is not drawn."""
    ((_, page),) = _pages(_built(BANKS[name]))
    text = dump(page)
    assert re.search(r"row +└( +─)+ +┘ *$", text, re.MULTILINE), text


# The rows that name one bank twice before an `Or`.
NAMED_TWICE = {
    "bank, an Or of the bank that the row names twice, in a row under a switch",
    "bank, an Or of the bank in a row that names the bank again",
    "bank, an Or of the bank in a row that names the bank again, under a switch",
}
OF_A_BANK = [
    name
    for name in BANKS
    if name.startswith(
        (
            "bank, an Or of the",
            "bank, an Or that names the",
            "bank, an Or in the first",
            "bank, a body",
            "bank, a feed of the terminal",
        )
    )
]


def test_an_or_of_a_bank_splits_before_the_terminals() -> None:
    """Sam chose this look on 2026-12-22 (`docs/decisions.md`).

    Each terminal stands on the branch that its wire leaves. LS1 and LS2
    use TB:2, so their branches split after it. LS3 stands on TB:1, because
    its wire leaves the name that the wire from P comes in at.
    """
    name = "bank, an Or that names the bank again in two of three branches, above a row"
    ((_, page),) = _pages(_built(BANKS[name]))
    rows = [line.split("row", 1)[1].split() for line in dump(page).splitlines() if " row " in line]
    assert [" ".join(row) for row in rows] == [
        "├ P:-TB[2]- ┬ ─ P:-LS1.no[13|14]- ┬ 1:-R1[A1|A2]- ─ ┤",
        "│ └ ─ P:-LS2.no[13|14]- ┤ │",
        "├ P:-TB[1]- ─ ─ P:-LS3.no[13|14]- ┘ │",
        "└ P:-TB[3]- ─ ─ P:-LS4.no[13|14]- ─ 2:-R2[A1|A2]- ─ ┘",
    ]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (
            "an Or of the bank in a row under a switch",
            [
                "└ P:-LS9.no[13|14]- ┬ 1:-TB[1]- ─ 1:-LS1.no[13|14]- ┬ 2:-R1[A1|A2]- ─ ┘",
                "└ -TB-2[2]- ─ 1:-LS2.no[13|14]- ┘",
            ],
        ),
        (
            "an Or of the bank in a row under an Or",
            [
                "└ ─ ┬ P:-LS8.no[13|14]- ┬ ─ ┬ 1:-TB[1]- ─ 1:-LS1.no[13|14]- ┬ 2:-R1[A1|A2]- ─ ┘",
                "└ P:-LS9.no[13|14]- ┘ └ -TB-2[2]- ─ 1:-LS2.no[13|14]- ┘",
            ],
        ),
        (
            "an Or of the bank in a row that names the bank again",
            [
                "└ P:-TB[1]- ─ P:-TB[2]- ┬ P:-LS1.no[13|14]- ┬ 1:-R1[A1|A2]- ─ ┘",
                "└ P:-LS2.no[13|14]- ┘",
            ],
        ),
    ],
)
def test_a_line_splits_before_the_terminals_wherever_it_comes_from(
    name: str, expected: list[str]
) -> None:
    """The wire into the bank ends at TB:1, and TB:2 stands in the branch of LS2."""
    ((_, page),) = _pages(_built(BANKS[f"bank, {name}"]))
    rows = [line.split("row", 1)[1].split() for line in dump(page).splitlines() if " row " in line]
    assert [" ".join(row) for row in rows] == expected


def test_the_rows_of_a_body_split_before_the_terminals() -> None:
    """The rows of a body follow the rule of the branches of an `Or`."""
    ((_, page),) = _pages(_built(BANKS["bank, a body whose last row names the bank again"]))
    rows = [line.split("row", 1)[1].split() for line in dump(page).splitlines() if " row " in line]
    assert [" ".join(row) for row in rows] == [
        "├ P:-TB[1]- ─ ─ P:-LS1.no[13|14]- ─ 1:-R1[A1|A2]- ─ ┤",
        "│ ┌ ─ P:-LS2.no[13|14]- ─ 2:-R2[A1|A2]- ─ ┤",
        "└ P:-TB[2]- ┴ ─ P:-LS3.no[13|14]- ─ 3:-R3[A1|A2]- ─ ┘",
    ]


def test_an_error_elsewhere_keeps_the_look_of_a_body() -> None:
    """The error is about LS9, which no row uses."""
    text = BANKS["bank, a body whose last row names the bank again"]
    more = text.replace(
        '    LS1 = LimitSwitch("LS1")\n',
        """    LS1 = LimitSwitch("LS1")
    LS9 = LimitSwitch("LS9")
""",
    )
    assert more != text
    built = ferrule.build(shapes._record(more))
    assert built.errors
    ((_, page),) = _pages(built)
    ((_, plain),) = _pages(_built(text))
    assert dump(page) == dump(plain)


def _named(page: Grid) -> list[str]:
    """Return the name of each terminal that stands on *page* with a line on its left."""
    return [
        glyph.text
        for glyph in page.glyphs
        if glyph.kind == "rail"
        and re.fullmatch(r"\w+-\w+", glyph.text)
        and "W" in page.cells[glyph.track, glyph.column].sides
    ]


# TB:1 stands to the right in the block below, and its wire comes from TB:5. The row of LS1 is the
# only one of its sheet that can draw the wire from P into the bar.
NAMED = {"bank, a row from the rail through a terminal that the block below feeds": ["TB-1"]}


@pytest.mark.parametrize("style", sorted(STYLES))
@pytest.mark.parametrize("name", sorted(DRAWINGS))
def test_no_line_goes_on_through_a_bare_name_of_a_terminal(name: str, style: str) -> None:
    """A line that goes on from a terminal passes its symbol. A name can only start a line."""
    pages = package(_built(DRAWINGS[name]), STYLES[style]).pages
    assert [text for page in pages for text in _named(page.placed.grid)] == NAMED.get(name, [])


_STRIPS = {
    "a bank": "A=Bank(8)",
    "a bank of one wire each": "A=Bank(12, wires=1)",
    "a comb": "A=Bank(6), J=Comb(), B=Bank(6)",
    "two banks": "A=Bank(6), B=Bank(6)",
}
_HEADERS = ("TB.A", "TB[1]", "TB[3]", "TB[1], TB[3]", "TB.B")
# The strip, and the terminals that a row names before it names the bank A again.
AFTER = {
    f"{name}, {header}": (strip, header)
    for name, strip in _STRIPS.items()
    for header in _HEADERS
    if header != "TB.B" or "B=" in strip
}
# The block that feeds the bank A, and what the block of the rows starts at.
FED = {
    "a feed, from the bank": ("P > N / feed(TB.A) / ", "TB.A"),
    "a feed, from the rail": ("P > N / feed(TB.A) / ", "P"),
    "a feed through a switch": ("P > N / with wire(LS9.no): feed(TB.A) / ", "TB.A"),
    "no feed, from the bank": ("", "TB.A"),
    "no feed, from the rail": ("", "P"),
}
_BOTH = "Or(And(TB.A, LS1.no), And(TB.A, LS2.no))"
NAMES = {
    "both branches": f"with wire({{0}}, {_BOTH}): load(R1)",
    "the first branch": "with wire({0}, Or(And(TB.A, LS1.no), LS2.no)): load(R1)",
    "the last branch": "with wire({0}, Or(LS1.no, And(TB.A, LS2.no))): load(R1)",
    "both rows of a body": "with wire({0}): /     with wire(TB.A, LS1.no): load(R1)"
    " /     with wire(TB.A, LS2.no): load(R2)",
    "the first row of a body": "with wire({0}): /     with wire(TB.A, LS1.no): load(R1)"
    " /     with wire(LS2.no): load(R2)",
    "the last row of a body": "with wire({0}): /     with wire(LS1.no): load(R1)"
    " /     with wire(TB.A, LS2.no): load(R2)",
    "a row below": "with wire({0}, LS1.no): load(R1) / with wire(TB.A, LS2.no): load(R2)",
}
ABOVE = {
    "nothing above": "",
    "a row above": "with wire(TB[1], LS3.no): load(R3) / ",
    "a load above": "load(R3) / ",
}


@pytest.mark.parametrize(
    ("after", "fed", "rows", "above", "turned"),
    cross(AFTER, FED, NAMES, ABOVE, {"as written": False, "turned": True}),
)
def test_a_bank_that_a_row_names_again_loses_no_wire(
    after: tuple[str, str], fed: tuple[str, str], rows: str, above: str, turned: bool
) -> None:
    """Each wire is on the page, and no terminal is drawn twice where a row goes on.

    A row can go from a terminal of the bank A to the bank B and back to that
    terminal. The page then draws the one wire between the two banks twice
    (#304 step 7).
    """
    (strip, header), (feed, source) = after, fed
    text = _drawing(strip, _sheets(f"{feed}{source} > N / {above}{rows.format(header)}"))
    project = shapes._record(text)
    built = ferrule.build(reverse(project) if turned else project)
    if built.errors:
        assert _lost(built) == []
        return
    back = header == "TB.B" and "wire({0}, LS1.no)" not in rows
    wires = {str(wire.id) for wire in built.wires}
    onward = {wire.split(">")[0] for wire in wires if wire.endswith((">LS1:13", ">LS2:13"))}
    known = [
        ("repeated", f"TB:{a}>TB:{b} into TB:{a}")
        for a in range(1, 7)
        for b in (7, 8)
        if back and f"TB:{a}" in onward and f"TB:{a}>TB:{b}" in wires
    ]
    for style in ("us", "iec"):
        assert faults(built, STYLES[style]) == known, style


# What each row goes through, and the pins whose wires stay on its one terminal.
WHOLE = {
    "a row that arrives from a switch": ("LS8.no, TB.A", ("LS8:14", "R9:A1")),
    "a row that arrives from the rail": ("TB.A, LS8.no", ("P", "LS8:13")),
    "a row that goes on to an Or": ("TB.A, Or(LS7.no, LS8.no)", ("P", "LS7:13")),
}


@pytest.mark.parametrize(
    ("count", "size", "above"),
    [
        (count, size, above)
        for count in range(1, 5)
        for size in sorted({max(count, 2), 4})
        for above in range(count + 1)
        if count + 3 <= 2 * size
    ],
)
@pytest.mark.parametrize("row", WHOLE)
def test_a_row_through_a_bank_keeps_one_terminal_wherever_it_stands(
    row: str, count: int, size: int, above: int
) -> None:
    """The bank has room for the row and for *count* loads, of which *above* stand above the row."""
    through, pins = WHOLE[row]
    loads = [f"load(R{n})" for n in range(1, count + 1)]
    blocks = [
        " / ".join(["TB.A > N", *loads[:above]]) if above else "",
        f"P > N / with wire({through}): load(R9)",
        " / ".join(["TB.A > N", *loads[above:]]) if above < count else "",
    ]
    built = _built(_drawing(f"A=Bank({size})", _sheets(" / ".join(filter(None, blocks)))))
    assert faults(built, STYLES["us"]) == []
    ends = [{str(wire.start), str(wire.end)} for wire in built.wires if wire.kind == "wire"]
    at = [next(iter(each - {pin})) for pin in pins for each in ends if pin in each]
    assert len(at) == 2 and len(set(at)) == 1


_BREAKERS = """from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    CB1, CB2 = (Breaker(f"CB{n}", poles=2) for n in (1, 2))
    PS1 = PowerSupply("PS1")
    TB = Strip("TB", A=Bank(6), N=Bank(6))
with Sheet("A"):
    with power(P, N):
        with wire((TB.A, TB.N), Or(CB1, And((TB.A, TB.N), CB2))): load(PS1)
"""


@pytest.mark.parametrize("style", sorted(STYLES))
def test_an_or_of_two_lines_splits_before_the_terminals_of_both_banks(style: str) -> None:
    built = ferrule.build(shapes._record(_BREAKERS))
    ((_, page),) = _pages(built, style)
    for pin, terminal in {
        "CB1:1": "1",
        "CB1:3": "7",
        "CB2:1": "2",
        "CB2:3": "8",
    }.items():
        assert _starts(page, pin) == {TerminalId("TB", terminal)}
    rows = [line for line in dump(page).splitlines() if " row " in line or " line " in line]
    symbols = [re.findall(r"TB\[(\d)\]", row) for row in rows]
    assert [each for each in symbols if each] == [["1"], ["7"], ["2"], ["8"]]


@pytest.mark.parametrize("style", sorted(STYLES))
@pytest.mark.parametrize("name", OF_A_BANK)
def test_no_terminal_of_an_or_looks_fed_by_another_one(name: str, style: str) -> None:
    """A row goes on from one symbol of each terminal, and no line runs from one into another one."""
    built = _built(BANKS[name])
    banked = Screws(built).bank_of
    along: set[tuple[NodeId | None, NodeId | None]] = set()
    for sheet, page in _pages(built, style):
        drawn = Counter(
            c.w.pin
            for c in page.cells.values()
            if c.token == "screw" and c.w is not None and set(c.sides) - {"W"}
        )
        # A sheet can hold a feed alone.
        assert set(drawn.values()) <= {1}, sheet.title
        names = [glyph.text for glyph in page.glyphs if glyph.kind == "rail"]
        assert not [text for text in names if re.fullmatch(r"TB-\d+", text)]
        for line in stretches([page]):
            ends = [(at[2], port.pin) for at, port in line.ends.items() if port.pin in banked]
            along |= {(a, b) for left, a in ends for into, b in ends if (left, into) == ("E", "W")}
    # The wire from P fills TB:1 when each terminal takes one wire, so LS1 uses TB:2. No branch
    # leaves TB:1, and it stands on the first one, as in a row of its own. When a row names the bank
    # twice, LS1 and LS2 share the terminal of the second name, and the wire from P has the first.
    fed = (TerminalId("TB", "1"), TerminalId("TB", "2"))
    assert along == ({fed} if "one wire" in name or name in NAMED_TWICE else set())


@pytest.mark.parametrize("way", sorted(WAYS))
@pytest.mark.parametrize("name", sorted(SWITCHES))
def test_each_row_from_a_bank_passes_its_own_terminal_wherever_the_feed_stands(
    name: str, way: str
) -> None:
    """The switches stand under each other, so the box of the field around them is in one piece."""
    text, symbols = SWITCHES[name]
    # A page has boxes when the location of the supply says which one is the panel.
    supply, panel = 'P, N = Rail.supply("P", "N")\n', 'with Location("Main"):\n'
    assert text.count(supply + panel) == 1
    built = _built(text.replace(supply + panel, f"{panel}    {supply}"))
    (page,) = [
        page
        for page in package(built, WAYS[way]).pages
        if any(glyph.text == "R1" for glyph in page.placed.grid.glyphs)
    ]
    glyphs = page.placed.grid.glyphs
    (rail,) = [g for g in glyphs if g.kind == "rail" and g.text.startswith("TB")]
    assert re.fullmatch("TB / [P1]", rail.text)
    rows = [
        {g.text: g.column for g in glyphs if g.track == rail.track + n and g.kind != "rail"}
        for n in range(1, 5)
    ]
    assert [sorted(row, key=row.__getitem__) for row in rows] == [
        [*filter(None, [symbol]), f"LS{n}", f"R{n}"] for n, symbol in enumerate(symbols, 1)
    ]
    columns = [row[f"LS{n}"] for n, row in enumerate(rows, 1)]
    assert len(set(columns)) == 1
    assert {row[symbol] for row, symbol in zip(rows, symbols, strict=True) if symbol} == {1}
    assert ("Field", ["LS1", "LS2", "LS3", "LS4"]) in boxes(page)
    assert faults(built, WAYS[way]) == []


@pytest.mark.parametrize("way", sorted(WAYS))
@pytest.mark.parametrize("name", sorted(CARDS))
def test_the_points_of_a_plc_on_a_bank_stand_in_one_column(name: str, way: str) -> None:
    """The first output passes a terminal of the bank, and the others stand under it.

    Those that follow each other share a box.
    """
    text, wanted = CARDS[name]
    built = _built(text)
    points = {part for box in wanted for part in box}
    drawn = {
        glyph.parts or (glyph.part,): glyph.column
        for page in package(built, WAYS[way]).pages
        for glyph in page.placed.grid.glyphs
        if glyph.device == "PLC1" and points.intersection([*glyph.parts, glyph.part])
    }
    assert sorted(drawn, key=str) == sorted(wanted, key=str)
    assert len({column for box, column in drawn.items() if str(box[0]).startswith("y")}) <= 1
    assert faults(built, WAYS[way]) == []


@pytest.mark.parametrize("way", sorted(WAYS))
def test_a_page_ends_when_two_outputs_of_a_plc_can_not_stand_in_one_column(
    way: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = ferrule.build(shapes._record(CHASING))
    assert "rows-joined" in {finding.code for finding in built.errors}
    walks = 0
    walk = compose._Composer.compose

    def counted(self: compose._Composer) -> Grid:
        nonlocal walks
        walks += 1
        assert walks <= 20, "the composer walks over the sheet without end"
        return walk(self)

    monkeypatch.setattr(compose._Composer, "compose", counted)
    page = package(built, WAYS[way]).pages[0]
    drawn = {glyph.part: glyph.column for glyph in page.placed.grid.glyphs if glyph.part}
    assert drawn["y[1]"] < drawn["y[5]"]


def _unmarked(built: BuiltProject, style: str) -> set[str]:
    """Return each terminal that a row from a bank leaves and that has no symbol under the bank's name.

    Only the first wire of each row in the body of a block from a bank
    counts. When rows of two blocks share that wire, as two outputs of a PLC
    do, only the first block has to draw it. The terminals come from the
    wires of the build. The symbols come from the tracks of the block, before
    the sheet is cut into pages.
    """
    wires = {wire.id: wire for wire in built.wires}
    banks: dict[NodeId, BankId] = {
        TerminalId(strip.tag, each.marking): BankId(strip.tag, each.bank)
        for strip in built.strips
        for each in strip.terminals
        if each.bank is not None
    }
    found: set[str] = set()
    for sheet in built.sheets:
        page = composed(built, sheet, STYLES[style])
        above: set[WireId] = set()
        for block in sheet.blocks:
            (source, *others) = block.sources
            if others or not isinstance(source, BuiltBankRef):
                continue
            bank = BankId(source.device, source.part)
            heads = [
                item.item if isinstance(item, BuiltEnd) else item.items[0]
                for item in block.body
                if isinstance(item, BuiltEnd) or (isinstance(item, BuiltRow) and item.items)
            ]
            into = {
                at.wire: at.pin
                for head in heads
                for ref in part_refs(head)
                for at in ref.pins[0][:1]
                if at.wire is not None and at.wire not in above
            }
            above |= into.keys()
            left = {
                end
                for each, pin in into.items()
                if (wire := wires[each]).kind != "bar"
                for end in wire.drawn or (wire.start, wire.end)
                if end != pin and banks.get(end, end) == bank
            }
            (tracks,) = [
                range(each.track, each.stop)
                for each in page.ranges
                if each.kind == "block" and not each.depth and each.line == block.line
            ]
            drawn = {
                cell.w.pin
                for (track, _), cell in page.cells.items()
                if track in tracks and cell.token == "screw" and cell.w is not None
            }
            found |= {str(pin) for pin in left - drawn}
    return found


@pytest.mark.parametrize("style", sorted(STYLES))
@pytest.mark.parametrize("name", [name for name in sorted(BANKS) if "power(TB." in BANKS[name]])
def test_each_terminal_that_a_row_from_a_bank_leaves_has_a_symbol_under_the_name_of_the_bank(
    name: str, style: str
) -> None:
    """The test reads the wires of the build. It doesn't ask `Screws.homes`, as the check of the pages does."""
    assert _unmarked(_built(BANKS[name]), style) == set()


@pytest.mark.parametrize(
    "name",
    [
        "two blocks that share its terminal",
        "a row from the rail through the terminal that two rows of the bank share",
        "a block from the bank whose rows all start at terminals drawn below",
    ],
)
def test_a_row_has_no_symbol_when_the_composer_knows_no_block_from_a_bank(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Screws, "homes", lambda self, blocks: {})
    assert _unmarked(_built(BANKS[f"bank, {name}"]), "us") == {"TB:1"}


@pytest.mark.parametrize("style", sorted(STYLES))
def test_the_check_reports_a_row_that_the_composer_gives_a_wrong_block(
    style: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The composer and the check both ask `Screws.homes`, so they share its mistakes.

    Two rows from the rail P share TB:2. The mistake says that the second
    one leaves the rail of a bank, so the page draws TB:2 again.
    """
    built = _built(BANKS["bank, two rows that name one terminal after the rail"])
    assert faults(built, STYLES[style]) == []

    def wrong(self: Screws, blocks: Sequence[BuiltPower]) -> dict[tuple[int, NodeId], int]:
        return {(id(blocks[0].body[1]), self.one(BankId("TB", "A"))): 1}

    monkeypatch.setattr(Screws, "homes", wrong)
    assert ("twice", "TB:2 drawn 2 times") in faults(built, STYLES[style])


def _terminals(page: Grid) -> list[str]:
    """Return the marking of each terminal symbol of *page*, from the top down."""
    return [
        cell.w.pin.marking
        for _, cell in sorted(page.cells.items())
        if cell.token == "screw" and cell.w and isinstance(cell.w.pin, TerminalId)
    ]


@pytest.mark.parametrize("style", sorted(STYLES))
@pytest.mark.parametrize(
    ("name", "drawn"),
    [
        (
            "bank, a block from the bank whose rows all start at terminals drawn below",
            ["1", "3", "3", "2", "1"],
        ),
        (
            "bank, a block from the bank whose only row starts at a terminal drawn below",
            ["3", "3"],
        ),
    ],
)
def test_a_block_from_a_bank_draws_a_terminal_that_a_row_of_the_rail_draws_too(
    name: str, drawn: list[str], style: str
) -> None:
    *_, (_, page) = _pages(_built(BANKS[name]), style)
    assert _terminals(page) == drawn
    assert [g.text for g in page.glyphs if g.kind == "rail" and "TB" in g.text] == ["TB / P"]


@pytest.mark.parametrize("style", sorted(STYLES))
def test_the_rows_of_two_blocks_from_a_bank_each_draw_the_terminal_that_they_share(
    style: str,
) -> None:
    """The feed draws TB:1, and so does each block. The two rows of the first block share it."""
    built = _built(BANKS["bank, two blocks that share its terminal"])
    ((_, page),) = _pages(built, style)
    assert _terminals(page) == ["1", "1", "1"]
    names = [g.text for g in page.glyphs if g.kind == "rail" and "TB" in g.text]
    assert names == ["TB / P", "TB / P"]
    assert faults(built, STYLES[style]) == []


@pytest.mark.parametrize("style", sorted(STYLES))
@pytest.mark.parametrize(
    "rows",
    [
        "P > N / with wire(TB[1], LS1.no): load(R1) / with wire(TB[3], TB[1], LS2.no): load(R2)"
        " / TB.A > N / with wire(TB[1]): load(R3)",
        "P > N / feed(TB[1]) / TB.A > N / with wire(TB[3], TB[1], LS1.no): load(R1)"
        " / with wire(TB[4], TB[1], LS2.no): load(R2)",
    ],
    ids=["two rows of the rail", "two rows of the bank"],
)
def test_two_rows_of_one_block_that_each_bring_a_wire_each_show_the_terminal(
    rows: str, style: str
) -> None:
    """The feed or the other block draws TB:1 a third time."""
    built = _built(_drawing("A=Bank(6)", _sheets(rows)))
    ((_, page),) = _pages(built, style)
    assert _terminals(page).count("1") == 3
    assert faults(built, STYLES[style]) == []


@pytest.mark.parametrize("style", sorted(STYLES))
@pytest.mark.parametrize("tag", ["TB[1]", "TB[4]"])
def test_two_rows_that_end_at_one_coil_through_one_terminal_draw_a_wire_twice(
    tag: str, style: str
) -> None:
    """The page draws the rows as written, so the wire from the terminal to the coil stands twice (#568)."""
    rows = f"P > N / with wire(LS1.no, {tag}): load(R1) / with wire(LS2.no, {tag}): load(R1)"
    built = _built(_drawing("A=Bank(6)", _sheets(rows)))
    number = tag[3]
    assert faults(built, STYLES[style]) == [("repeated", f"TB:{number}>R1:A1 into R1:A1")]


@pytest.mark.parametrize("style", sorted(STYLES))
def test_the_check_asks_for_the_name_of_the_bank_that_a_block_starts_at(style: str) -> None:
    """The name "TB-1 / P" in its place gives one terminal, and the rows leave four of them."""
    built = _built(BANKS["bank, four switches, the feed above"])
    ((sheet, page),) = _pages(built, style)
    bank = BankId("TB", "A")
    ((at, cell),) = [(a, c) for a, c in page.cells.items() if c.w and bank in c.w.names]
    assert cell.w is not None
    names = tuple(TerminalId("TB", "1") if name == bank else name for name in cell.w.names)
    cells = {**page.cells, at: replace(cell, w=replace(cell.w, names=names))}
    (told,) = mismatches(built, sheet, [replace(page, cells=cells)])
    assert "the name of rail TB:A is not drawn" in told.message


@pytest.mark.parametrize("style", sorted(STYLES))
def test_a_row_that_taps_the_block_above_leaves_the_feed_of_the_bank_drawn(style: str) -> None:
    """The feed from P lands on TB:2, which both sheets draw. Sheet A draws the feed at the name "TB / P"."""
    name = "bank, a row from the rail through a terminal of the block above, fed on another sheet"
    built = _built(BANKS[name])
    page = next(page for _, page in _pages(built, style))
    assert [g.text for g in page.glyphs if g.kind == "rail" and "TB" in g.text] == ["TB / P"]


def _lost(built: BuiltProject) -> list[tuple[str, str]]:
    """Return each pin that no line joins, and each line that the build does not have, on the pages of *built*.

    *built* can have an error, for which `faults` returns nothing. Such a
    build can lack the wire that feeds a terminal, so what else the pages
    do not draw is no fault here.
    """
    pages = package(built, STYLES["us"]).pages
    return [
        (fault.kind, fault.text)
        for sheet in built.sheets
        if (own := [page.placed.grid for page in pages if page.number == sheet.number])
        for fault in check_pages(own, built, sheet)
        if fault.kind in ("loose", "false", "unlisted", "short")
    ]


# In seed 372, a block draws the full bank that it starts from beside its first row. The line of
# that row comes from TB:6, which a row above draws.
# In seed 64, no wire comes to the feed of TB.A, so the page draws its symbol with no line.
ERRORS = {
    **WRONG,
    "a block that starts from a full bank": random_errors(372),
    "a feed with no wire": random_errors(64),
}


@pytest.mark.parametrize("name", ERRORS)
def test_a_build_with_an_error_draws_each_row_on_from_its_terminal(name: str) -> None:
    built = ferrule.build(shapes._record(ERRORS[name]))
    assert built.errors
    assert _lost(built) == []


@pytest.mark.parametrize(
    "first", [0, *(pytest.param(n, marks=HYPOTHESIS) for n in range(40, 400, 40))]
)
def test_a_random_bank_with_an_error_draws_each_row_on_from_its_terminal(first: int) -> None:
    wrong = 0
    for seed in range(first, first + 40):
        built = ferrule.build(shapes._record(random_errors(seed)))
        wrong += bool(built.errors)
        assert _lost(built) == [], seed
    # A few of the drawings have no error, because no row lands on the bank.
    assert wrong > 35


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
    """A block whose only feed names a terminal that a block above feeds adds no track to the page."""
    two = DRAWINGS["bank, two feeds of one terminal"]
    second = two.rindex("    with power(P, ret=N)")
    ((_, page),) = _pages(_built(two))
    ((_, alone),) = _pages(_built(two[:second]))
    assert two[second:].count("feed(") == 1
    assert page.tracks == alone.tracks


@pytest.mark.parametrize("name", sorted({**BANKS, **PAST}))
def test_the_check_reports_each_line_lost_at_a_bank(name: str) -> None:
    assert lost_lines(_built(DRAWINGS[name])) == []


@pytest.mark.parametrize("name", sorted({**BANKS, **PAST}))
def test_the_check_reports_each_symbol_and_name_lost_at_a_bank(name: str) -> None:
    assert holes(_built(DRAWINGS[name]))[0] == []


# Rows that end at a terminal or go on from it. The set holds the terminals of sheet A whose line
# a row goes on from. The page draws no line that leaves the other terminals of the rows.
_LINED = "A=Bank(6), N=Bank(4)"
LEAVES: dict[str, tuple[str, str, set[str]]] = {
    "a row of one line": (_LINED, "P > N / with wire(TB[1], LS1.no): load(R1)", {"1"}),
    "a row of one line that goes on in its body": (
        _LINED,
        "P > N / with wire(TB[1]): /     with wire(LS1.no): load(R1)",
        {"1"},
    ),
    "a row that goes on along the bar": (
        _LINED,
        "P > N / with wire(TB[1]): /     with wire(TB[4], LS1.no): load(R1)",
        {"1", "4"},
    ),
    "a row that ends at an `as` name": (
        _LINED,
        "P > N / with wire(TB[1]) as X: ... / X > N / with wire(LS1.no): load(R1)",
        {"1"},
    ),
    "a row that ends at an `as` name that nothing uses": (
        _LINED,
        "P > N / with wire(LS1.no, TB[1]) as X: /     with power(P, ret=N): load(R1)",
        set(),
    ),
    "a row that ends at an `as` name, and only a block from the rail is in it": (
        _LINED,
        "P > N / with wire(LS1.no, TB[1]) as X: /     with power(X, ret=N):"
        " /         with power(P, ret=N): load(R1)",
        set(),
    ),
    "a row that goes on through a block at its `as` name": (
        _LINED,
        "P > N / with wire(LS1.no, TB[1]) as X: /     with power(X, ret=N):"
        " /         with power(P, ret=N): load(R1) /         load(R2)",
        {"1"},
    ),
    "a row that goes on along the bar through a block at its `as` name": (
        _LINED,
        "P > N / with wire(LS1.no, TB[1]) as X: /     with power(X, ret=N):"
        " /         with wire(TB[4], LS2.no): load(R2)",
        {"1", "4"},
    ),
    "a row whose `as` name starts a block in it and a block below it": (
        _LINED,
        "P > N / with wire(LS1.no, TB[1]) as X: /     with power(X, ret=N):"
        " /         with power(P, ret=N): load(R1) / X > N / load(R2)",
        {"1"},
    ),
    "a row that a `ret=` names, with a block from the rail inside": (
        _LINED,
        "N > N / with wire(LS1.no, TB[1]) as X: /     with power(P, ret=X): load(R1)",
        {"1"},
    ),
    "an Or whose branches start at terminals of their own": (
        _LINED,
        "P > N / with wire(TB.A, Or(And(TB.A, LS1.no), And(TB.A, LS2.no), LS3.no)): load(R1)",
        {"1", "2"},
    ),
    "a row of two lines": (
        _LINED,
        "P > N / with power(P, N): /     with wire((TB[1], TB[7])): feed((TB[3], TB[9]))",
        {"1", "7"},
    ),
    "a row of two lines, of which one ends at the terminal of its header": (
        _LINED,
        "P > N / with power(P, N): /     with wire((TB[2], TB[7])):"
        " /         with wire((TB[3], TB[8])): feed((TB[3], TB[9]))",
        {"2", "7", "8"},
    ),
    "a row of two lines, of which the other ends at the terminal of its header": (
        _LINED,
        "P > N / with power(P, N): /     with wire((TB[2], TB[7])):"
        " /         with wire((TB[3], TB[8])): feed((TB[4], TB[8]))",
        {"2", "3", "7"},
    ),
    "a row of two lines that end at the terminals of its header": (
        _LINED,
        "P > N / with power(P, N): /     with wire((TB[1], TB[7])): feed((TB[1], TB[7]))",
        set(),
    ),
}


@pytest.mark.parametrize("name", LEAVES)
def test_the_check_finds_each_line_of_a_row_that_hangs(name: str) -> None:
    """The page is right, and it gets a fault at a terminal when the line that leaves it is gone."""
    strip, rows, leaves = LEAVES[name]
    built = _built(_drawing(strip, _sheets(rows)))
    ((sheet, page),) = _pages(built)
    assert check_pages([page], built, sheet) == []
    found: set[str] = set()
    for at, cell in page.cells.items():
        if cell.token != "screw" or cell.w is None or "E" not in cell.sides:
            continue
        faults_ = check_pages(erased([page], [(0, at, "E")]), built, sheet)
        hangs = [f.text for f in faults_ if f.kind == "loose" and "TB:" in f.text]
        assert hangs == [f"the line at {cell.w.pin}, which ends in the air"], cell.w.pin
        found.add(str(cell.w.pin).removeprefix("TB:"))
    assert found == leaves


def test_a_line_may_end_at_a_terminal_of_a_bar_only_when_another_one_goes_on() -> None:
    """The wire from P ends at TB:2, as at a feed, and the row of LS2 goes on from TB:3.

    The comb and R4 leave room for one more wire on each terminal of the strip.
    """
    rows = "TB[3] > N / load(R4) / P > N / with wire(TB.B, LS2.no): load(R2)"
    built = _built(_drawing("A=Bank(1), J=Comb(), B=Bank(2)", _sheets(rows)))
    ((sheet, page),) = _pages(built)
    symbols = {
        str(cell.w.pin): (at, cell.sides)
        for at, cell in page.cells.items()
        if cell.token == "screw" and cell.w is not None
    }
    assert symbols["TB:2"][1] == "W" and "E" in symbols["TB:3"][1]
    assert check_pages([page], built, sheet) == []
    gone = check_pages(erased([page], [(0, symbols["TB:3"][0], "E")]), built, sheet)
    hangs = sorted(fault.text for fault in gone if fault.kind == "loose" and "TB:" in fault.text)
    assert hangs == [f"the line at TB:{n}, which ends in the air" for n in (2, 3)]


def test_a_line_that_runs_along_the_bars_to_the_next_terminal_is_needed() -> None:
    """The feed ends at TB:1, so nothing else on the page leads to TB:2, or to TB:3 and LS4."""
    rows = "P > N / feed(TB.A) / P > N / with wire(TB.B, TB.A, LS4.no): load(R4)"
    strip = "A=Bank(6, wires=1), J=Comb(), B=Bank(6, wires=1)"
    built = _built(_drawing(strip, _sheets(rows)))
    ((sheet, page),) = _pages(built)
    (at,) = [at for at, cell in page.cells.items() if cell.w and str(cell.w.pin) == "TB:8"]
    gone = check_pages(erased([page], [(0, at, "E")]), built, sheet)
    assert {fault.text for fault in gone} == {
        "TB:8>TB:2",
        "what feeds TB:2",
        "what feeds TB:3",
    }


@pytest.mark.parametrize("style", sorted(STYLES))
def test_a_row_goes_on_from_a_symbol_of_the_terminal_that_a_feed_draws(style: str) -> None:
    """The feed ends at TB:2. The row of LS3 goes on from a symbol of TB:2 and not from its name."""
    built = _built(BANKS["bank, three rows of a bank, below a feed through a switch"])
    ((_, page),) = _pages(built, style)
    symbols = [
        ("E" in cell.sides, page.glyphs[cell.glyph].kind)
        for _, cell in sorted(page.cells.items())
        if cell.glyph is not None and cell.w is not None and str(cell.w.pin) == "TB:2"
    ]
    assert symbols == [(False, "end"), (True, "terminal")]
    assert _starts(page, "LS3:13") == {TerminalId("TB", "2")}


def test_a_branch_with_a_terminal_of_another_bank_takes_no_terminal_of_the_row() -> None:
    """LS5 goes on from TB:1. The branches of LS7 and LS9 name TB:5, and take nothing before it."""
    built = _built(BANKS["bank, an Or after two banks, with an Or in its second branch"])
    _, page = next(_pages(built))
    for pin, terminal in {"LS5:13": "1", "LS7:13": "5", "LS8:13": "3", "LS9:13": "5"}.items():
        assert _starts(page, pin) == {TerminalId("TB", terminal)}


def test_two_items_that_name_one_terminal_in_two_ways_need_one_symbol() -> None:
    """The bank of the first row lands on the terminal that the second row names."""
    rows = "P > N / with wire(TB.A, LS1.no): load(R1) / with wire(TB[1], LS2.no): load(R2)"
    built = _built(_drawing("A=Bank(4)", _sheets(rows)))
    ((sheet, page),) = _pages(built)
    pins = [c.w.pin for c in page.cells.values() if c.token == "screw" and c.w is not None]
    assert pins.count(TerminalId("TB", "1")) == 1
    assert check_pages([page], built, sheet) == []


def _starts(page: Grid, pin: str) -> set[NodeId]:
    """Return the terminals where the line into *pin* starts, from the symbols and the names that it leaves."""
    (line,) = [
        line
        for line in stretches([page])
        if any(str(p.pin) == pin and at[2] == "W" for at, p in line.ends.items())
    ]
    return {
        name
        for at, port in line.ends.items()
        if at[2] != "W"
        for name in (port.pin, *port.names)
        if isinstance(name, TerminalId)
    }


@pytest.mark.parametrize("style", sorted(STYLES))
def test_each_branch_starts_at_the_terminal_that_its_wire_leaves(style: str) -> None:
    """A line from TB:1 that met the line from TB:2 would show no fault, because the bar joins the two."""
    built = _built(BANKS["bank, an Or with the terminal of the row above in one branch"])
    assert {"TB:1>LS2:13", "TB:2>LS3:13"} <= {str(wire.id) for wire in built.wires}
    ((_, page),) = _pages(built, style)
    assert _starts(page, "LS2:13") == {TerminalId("TB", "1")}
    assert _starts(page, "LS3:13") == {TerminalId("TB", "2")}


_TWO_BANKS = _drawing(
    "A=Bank(4), B=Bank(4)",
    _sheets(
        "P > N / with wire(TB.A, LS1.no): load(R1) / with wire(TB.B, LS2.no): load(R2)",
        "P > N / with wire(TB.A, LS3.no): load(R3)",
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
    (told,) = mismatches(built, sheet, [moved])
    text = "the wire from TB:2 to LS3:13 is drawn at another terminal of the same jumper bar"
    assert text in told.message


@pytest.mark.parametrize("style", ["us", "iec"])
@pytest.mark.parametrize(
    "strip", ["T=Terminals([5, 6], wires=6)", "A=Bank(4, wires=6), T=Terminals([5], wires=6)"]
)
def test_a_block_at_a_terminal_that_no_wire_joins_to_the_rail_starts_at_a_name(
    strip: str, style: str
) -> None:
    """Only the feed of sheet B joins the terminal to P, so no line of sheet A runs there from P."""
    pin = TerminalId("TB", "6" if "6]" in strip else "1")
    inner = f"with power(TB[{pin.marking}], ret=N): load(R1)"
    built = _built(
        _drawing(
            strip,
            _sheets(
                f"P > N / {inner} / load(R2)",
                f"P > N / with wire(TB[5]): feed(TB[{pin.marking}])",
            ),
        )
    )
    (page, _) = (page for _, page in _pages(built, style))
    assert [c for c in page.cells.values() if c.w and pin in c.w.names]


@pytest.mark.parametrize("style", sorted(STYLES))
@pytest.mark.parametrize(
    ("name", "given"),
    [
        ("above the feed of that bank", ["TB-4 / P"]),
        ("below the feed of that bank", ["TB-3 / P"]),
        ("before the sheet that feeds that bank", ["TB-4 / P"]),
        ("after the sheet that feeds that bank", ["TB-4 / P"]),
        ("with one wire at each terminal", ["TB-5 / P"]),
    ],
)
def test_a_row_starts_at_a_name_when_nothing_on_the_page_feeds_its_terminal(
    name: str, given: list[str], style: str
) -> None:
    """P has a wire to bank A alone, so no line of P runs to bank B."""
    built = _built(BANKS[f"bank, an Or that spills to a second bank, {name}"])
    named = [
        (g.text, page.cells[g.track, g.column].sides)
        for _, page in _pages(built, style)
        for g in page.glyphs
        if " / P" in g.text and not g.across
    ]
    assert sorted(text for text, _ in named) == given
    assert {sides for _, sides in named} == {"E"}


@pytest.mark.parametrize("name", sorted(DRAWINGS))
def test_no_symbol_follows_the_name_of_its_terminal(name: str) -> None:
    """A name such as "TB-1 / P" stands for the terminal."""
    for sheet, page in _pages(_built(DRAWINGS[name])):
        for line in stretches([page]):
            named = {
                pin
                for _, at, _ in line.ends
                if (cell := page.cells[at]).token == "name" and cell.sides == "E" and cell.w
                for pin in cell.w.names
            }
            symbols = {
                cell.w.pin
                for _, at, _ in line.ends
                if (cell := page.cells[at]).token == "screw" and cell.w
            }
            assert not named & symbols, sheet.title


@pytest.mark.parametrize("name", sorted(DRAWINGS))
def test_each_line_into_a_terminal_starts_at_a_symbol_a_line_or_a_name(name: str) -> None:
    built = _built(DRAWINGS[name])
    bars = Screws(built).bank_of
    for sheet, page in _pages(built):
        bare = [
            cell.w.pin
            for cell in page.cells.values()
            if cell.token == "screw" and cell.w and cell.w.pin in bars and cell.sides == "E"
        ]
        assert bare == [], sheet.title


@pytest.mark.parametrize("style", sorted(STYLES))
def test_a_block_inside_a_block_from_the_rail_leaves_the_name_of_its_strip(style: str) -> None:
    """TB:2 has no wire from P, so its line starts at a name of its own and not from nothing."""
    built = _built(BANKS["bank, a block from a terminal inside a block from the rail"])
    page = next(page for _, page in _pages(built, style))
    (name,) = [i for i, g in enumerate(page.glyphs) if g.text == "TB / P"]
    (cell,) = [c for c in page.cells.values() if c.glyph == name]
    assert cell.sides


@pytest.mark.parametrize("name", sorted(DRAWINGS))
def test_the_check_reports_a_name_at_the_head_of_a_block_that_no_line_leaves(name: str) -> None:
    built = _built(DRAWINGS[name])
    # On a build with an error, a page can keep a name that no line leaves.
    for sheet, page in () if built.errors else _pages(built):
        for index, glyph in enumerate(page.glyphs):
            if not glyph.across or glyph.kind not in ("rail", "point"):
                continue
            on = [(at, c.sides) for at, c in page.cells.items() if c.glyph == index]
            ends = [(0, at, side) for at, sides in on for side in SIDES if side in sides]
            found = check_pages(erased([page], ends), built, sheet)
            text = f"the line from the name {glyph.text}"
            assert ("undrawn", text) in {(f.kind, f.text) for f in found}, (sheet.title, glyph.text)


def test_a_row_brings_no_wire_to_a_terminal_that_the_wire_does_not_end_at() -> None:
    """The branch of LS4 names TB:5. The wire TB:12>TB:2 lands on another terminal of the same comb."""
    built = _built(BANKS["bank, a comb with rows and a branch that enter both banks"])
    ends = {wire.id: wire.drawn or (wire.start, wire.end) for wire in built.wires}
    first = [
        ref.pins[0][0]
        for sheet in built.sheets
        for ref, _ in row_refs(sheet, {})
        if ref.pins and ref.pins[0] and isinstance(ref.pins[0][0].pin, TerminalId)
    ]
    assert TerminalId("TB", "5") in {at.pin for at in first}
    assert all(at.pin in ends[at.wire] for at in first if at.wire is not None)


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
        "TB:2 is not drawn; TB:A is drawn as a terminal, but no wire of this sheet ends at it;"
        " the wire from TB:2 to LS3:13 is drawn at another terminal of the same jumper bar"
    )


def _sheet(built: BuiltProject, title: str) -> tuple[BuiltSheet, Grid]:
    """Return the sheet with *title* and its one page."""
    ((sheet, page),) = [each for each in _pages(built) if each[1].title == title]
    return sheet, page


def _strayed(pages: list[Grid], built: BuiltProject, sheet: BuiltSheet) -> list[str]:
    """Return each wire of a device that *pages* draw at the wrong terminal of a jumper bar."""
    return [f.text for f in check_pages(pages, built, sheet) if f.kind == "strayed"]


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
                    "X > N / with wire(LS1.no): load(R2)",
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
    assert _strayed([page], built, sheet) == []


# Rows that use the bar at another terminal than the one that the wire from P lands on.
FED = {
    "two rows, each at a terminal of its own": (
        "P > N / with wire(TB[2], LS1.no): load(R1)",
        "P > N / with wire(TB[1], LS3.no): load(R3) / with wire(TB[3], LS4.no): load(R4)",
    ),
    "two rows at a terminal that the bar feeds": (
        "P > N / with wire(TB[2], LS1.no): load(R1)",
        "P > N / with wire(TB.A, LS3.no): load(R3) / with wire(TB.A, LS4.no): load(R4)",
    ),
    "a row below a block that starts at the terminal of the wire": (
        "P > N / with wire(TB[2], LS1.no): load(R1)",
        "TB[2] > N / load(R2) / P > N / with wire(TB.A, LS3.no): load(R3) / load(R4)",
    ),
    "one sheet": (
        "P > N / with wire(TB[2], LS1.no): load(R1)"
        " / TB[2] > N / load(R2) / P > N / with wire(TB[3], LS3.no): load(R3)",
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
        assert _strayed([page], built, sheet) == [], dump(page)
        for wire in built.wires:
            if wire.sheet != sheet.number or not str(wire.end).startswith("LS"):
                continue
            wrong = _to(page, wire.start, TerminalId("TB", "6"))
            assert str(wire.id) in _strayed([wrong], built, sheet)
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
    compared = 0
    for seed in range(first, first + 5):
        text = random_banks(seed)
        found: list[set[tuple[str, str]]] = []
        for each in ("a rail", source):
            built = ferrule.build(shapes._record(fed_from(each, text)))
            if built.errors:
                break
            # A cut can put a sheet on several pages, and not at the same place for each source.
            pages = package(built, STYLES[style]).pages
            found.append(
                {
                    (str(sheet.title), fault)
                    for sheet in built.sheets
                    if sheet.title != "F"
                    for fault in _strayed(
                        [page.placed.grid for page in pages if page.number == sheet.number],
                        built,
                        sheet,
                    )
                }
            )
        if len(found) < 2:
            continue
        rail, other = found
        assert rail == other, seed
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
            f"P > N / with wire({place}, TB[1], LS1.no): load(R1)",
            f"P > N / with wire({place}, TB.A, LS2.no): load(R2)",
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
        assert _strayed([page], built, sheet) == [], dump(page)


def test_a_device_in_a_row_must_reach_the_terminal_of_its_wire() -> None:
    """The page draws TB:3 in place of TB:2. The line from LS9 is wrong, and one from P is not."""
    for row, wires in (
        ("with wire(TB[2], LS1.no): load(R1)", ["TB:2>LS1:13"]),
        ("with wire(LS9.no, TB[2], LS1.no): load(R1)", ["LS9:14>TB:2", "TB:2>LS1:13"]),
    ):
        built = _built(_drawing("A=Bank(4)", _sheets(f"P > N / {row}")))
        ((sheet, page),) = _pages(built)
        wrong = _to(page, TerminalId("TB", "2"), TerminalId("TB", "3"))
        assert _strayed([wrong], built, sheet) == wires


# Pages with a line along a jumper bar past a terminal of it that the sheet doesn't draw.
PASSING = {
    # The line from TB:1 to TB:3 passes TB:2, which only sheet B draws.
    "a terminal of another sheet": _drawing(
        "A=Bank(8)",
        _sheets(
            "TB.A > N / with wire(TB.A, LS1.no): load(R1)"
            " / P > N / with wire(TB.A, TB[3], Or(LS2.no, LS3.no)): load(R2)",
            "TB[2] > N / with wire(LS4.no): load(R3) / with wire(LS5.no): load(R4)",
        ),
    ),
    # The arrow of X leaves the line from TB:1 to TB:3.
    "a terminal of another sheet, and an arrow on the line": _drawing(
        "A=Bank(4)",
        _sheets(
            "P > N / with wire(TB[1]) as X: /     with wire(TB.A, LS1.no): load(R1)",
            "TB[2] > N / load(R2) / load(R4) / X > N / load(R3)",
        ),
    ),
    # Sheet S fills the four terminals. The line of the other sheet runs from the full bank to TB:3
    # and passes TB:4, which that sheet draws only as the name of its rail.
    "a terminal that only the rail names": probes.bank_sheet(
        "with power(TB.P, ret=N1):\n"
        + "".join(f"    load(R{n})\n" for n in range(1, 6))
        + "    with wire(PLC1.y[1]): load(R6)\n    load(R7)\n    load(R8)\n",
        fed=False,
        size=4,
        later="with power(TB.P, ret=N1):\n"
        "    load(R9)\n"
        "    with wire(TB.P, TB[3], PLC1.y[2]): load(R10)\n",
    ),
}


@pytest.mark.parametrize("name", PASSING)
def test_a_line_between_two_terminals_of_a_bar_stands_for_the_bar(name: str) -> None:
    built = ferrule.build(shapes._record(PASSING[name]))
    for sheet, page in _pages(built):
        assert check_pages([page], built, sheet) == []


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
    found = _strayed([replace(page, cells=cells)], built, sheet)
    assert found == (["TB:2>LS3:13"] if strayed else [])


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


def test_a_rail_from_a_bank_never_gives_a_terminal_outside_the_bank() -> None:
    """The return of R1 goes through TB:1 on its way to bank A, so TB-1 is no name of the rail."""
    built = _built(BANKS["bank, a return through a terminal of no bank"])
    pages = [dump(page) for _, page in _pages(built)]
    assert any("<TB / N>" in page for page in pages)
    assert not any("<TB-1 / N>" in page for page in pages)


@pytest.mark.parametrize("style", sorted(PRESETS))
def test_a_return_stub_gives_the_terminal_that_the_drawing_names(style: str) -> None:
    """A block without loads has no right rail on the page, so only the stub can say which terminal it is."""
    built = _built(BANKS["bank, a box of terminals in the field"])
    texts = {
        line.text
        for page in package(built, PRESETS[style]).pages
        for put in page.placed.puts
        for line in put.texts
    }
    assert {f"BOX1-{n}.3 / 0V" for n in range(1, 5)} <= texts
    assert "BOX1 / 0V" not in texts
