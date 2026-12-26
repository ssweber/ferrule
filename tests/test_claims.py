"""The table of `ferrule.grid.claims` says which item of a sheet draws each terminal, and the page follows it."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

import pytest
import test_shapes as shapes
from bank_shapes import BANKS, COMBS, _drawing, _sheets, random_banks
from crossed import HYPOTHESIS, cross
from pinned_shapes import PINNED
from probes import SOURCES
from return_shapes import RETURNS
from terminal_faults import BANK_FAULTS, PROBE_FAULTS, faults
from test_resolve import ORDERS, reverse
from ways import STYLES

import ferrule
from ferrule.boxes import Box, box, header
from ferrule.built import BuiltEnd, BuiltPower, BuiltProject, BuiltRow, BuiltSheet
from ferrule.grid.cells import Grid
from ferrule.grid.claims import Claim, Claims, Spot, claims
from ferrule.grid.compose import grid
from ferrule.grid.screws import StripEnd
from ferrule.ids import TerminalId

FOUR = "T=Terminals(4, wires=4)"
SHARED = {
    "an Or whose branches are terminals alone": _drawing(
        "A=Bank(6)",
        _sheets(
            "P > N / with wire(TB[1], LS1): load(R1) / with wire(TB[2], LS2): load(R2)"
            " / with wire(Or(TB[1], TB[2]), LS3): load(R3)"
        ),
    ),
    "an Or whose branches are terminals alone, above their rows": _drawing(
        "A=Bank(6)",
        _sheets(
            "P > N / with wire(Or(TB[1], TB[2]), LS3): load(R3)"
            " / with wire(TB[1], LS1): load(R1) / with wire(TB[2], LS2): load(R2)"
        ),
    ),
    "two branches that start at one terminal of a bank": _drawing(
        "A=Bank(4)",
        _sheets(
            "P > N / with wire(TB.A, LS1): load(R1)"
            " / with wire(Or(And(TB[1], LS2), And(TB[1], LS3))): load(R2)"
        ),
    ),
    "a group of terminals of a bank": _drawing(
        "A=Bank(4)",
        _sheets(
            "P > N / with wire(TB.A, LS1): load(R1)"
            " / with wire((TB[1],), LS2): load(R2) / with wire((TB[1],), LS3): load(R3)"
        ),
    ),
    "a group of two terminals, and a row that names one of them": _drawing(
        FOUR,
        _sheets(
            "P > N / with wire(TB[1], LS1): load(R1) / with power(P, N):"
            " /     with wire((TB[1], TB[2])): feed((TB[3], TB[4]))"
        ),
    ),
    "a terminal after an Or, in a row whose line starts at a tap": _drawing(
        FOUR,
        _sheets(
            "P > N / with wire(TB[2], TB[3], LS1): load(R1)"
            " / with wire(Or(TB[2], TB[4]), TB[3], LS2): load(R2)"
        ),
    ),
    "a feed of a bank whose terminal a row names": _drawing(
        "A=Bank(6)", _sheets("P > N / feed(TB.A) / with wire(TB[1], LS1): load(R1)")
    ),
    "a bank with a terminal in one branch": _drawing(
        "A=Bank(4)", _sheets("P > N / with wire(TB.A, Or(LS1, And(TB.A, LS2))): load(R1)")
    ),
}
"""Drawings in which several items name one terminal, and each terminal has one symbol."""

LINES = {
    name: shapes.drawing(rows)
    for found in (shapes.SHAPES, shapes.SHEETS, shapes.UNDER_OTHER_ROWS, shapes.ON_THE_LINE)
    for name, rows in found.items()
}
"""Drawings of each kind of part, such as a ZIPLink, a field cable and a cordset."""

# The drawings of `ORDERS` that issue #304 names, and the examples. The other drawings of `ORDERS`
# are about wiring, and `make test-hypothesis` runs them.
NAMED = (
    "tumbler",
    "pump",
    "strip, or wire counts",
    "strip, or wires, contacts in one, one rail",
    "joined supply, both + screws feed one terminal",
    "cable, two paths to one core",
)


def _named(name: str) -> bool:
    kinds = ("paths, ", "one Or, ", "strip, or meets, ")
    return name in NAMED or (name.startswith(kinds) and not name.endswith("in error"))


def _every(nth: int, drawings: Mapping[str, str]) -> list[Any]:
    """Return a case for each of *drawings*. The usual run takes one in *nth*."""
    return [
        pytest.param(n, text, id=n, marks=() if k % nth == 0 else HYPOTHESIS)
        for k, (n, text) in enumerate(drawings.items())
    ]


BARS = {**SHARED, **BANKS, **COMBS, **RETURNS}
SHAPES = {**BARS, **SOURCES}
DRAWINGS = [
    *_every(1, {**BARS, **LINES}),
    *_every(3, {n: text for n, text in SOURCES.items() if n not in BARS}),
    *(pytest.param(n, text, id=n) for n, text in ORDERS.items() if _named(n)),
    *(
        pytest.param(n, text, id=n, marks=HYPOTHESIS)
        for n, text in {**PINNED, **ORDERS, **shapes.generated()}.items()
        if n not in SHAPES and not (n in ORDERS and _named(n))
    ),
]


def _build(text: str) -> BuiltProject:
    return ferrule.build(shapes._record(text))


def _tables(built: BuiltProject) -> Iterator[tuple[BuiltSheet, Claims]]:
    for sheet in built.sheets:
        yield sheet, claims(built, sheet)


# ── The table ──────────────────────────────────────────────────────────


def _named_terminals(sheet: BuiltSheet) -> Counter[StripEnd]:
    """Count the lines of the headers and the ends of *sheet* that name each terminal."""
    found: Counter[StripEnd] = Counter()

    def count(each: Box) -> None:
        for inner in each.boxes:
            count(inner)
        if each.kind == "part":
            for line in getattr(each.item, "pins", ()):
                if line and isinstance(line[0].pin, StripEnd):
                    found[line[0].pin] += 1

    def walk(body: Sequence[BuiltPower | BuiltRow | BuiltEnd]) -> None:
        for item in body:
            if isinstance(item, BuiltEnd):
                count(box(item.item, {}))
                continue
            if isinstance(item, BuiltRow):
                count(header(item.items, {}))
            walk(item.body)

    walk(sheet.blocks)
    return found


def _broken(sheet: BuiltSheet, table: Claims) -> list[str]:
    """Return each place where *table* contradicts itself, or leaves out a terminal that *sheet* names."""
    broken = []
    for pin, spot in table.owner.items():
        if table.spots[spot] != Claim(pin, True):
            broken.append(f"{pin} has the owner {spot}")
    if table.owner.keys() != {claim.pin for claim in table.spots.values() if claim.draws}:
        broken.append("a terminal with a symbol has no owner")
    if len(set(table.lines.values())) != len(table.lines):
        broken.append("two lines have one spot")
    found = Counter(c.pin for spot, c in table.spots.items() if spot.role != "contact")
    if found != _named_terminals(sheet):
        broken.append("the table and the sheet name other terminals")
    return broken


@pytest.mark.parametrize(("name", "text"), DRAWINGS)
def test_each_terminal_that_a_sheet_names_has_one_spot_that_draws_it(name: str, text: str) -> None:
    for sheet, table in _tables(_build(text)):
        assert _broken(sheet, table) == []


@pytest.mark.parametrize(("name", "text"), _every(16, SHAPES))
def test_the_order_of_the_declarations_does_not_change_the_table(name: str, text: str) -> None:
    """Turning the rows around as well can change who draws a terminal. The table is still whole."""
    built = _build(text)
    turned = shapes._record(text)
    for found in (turned.locations, turned.rails, turned.devices, turned.strips, turned.cables):
        found.reverse()
    again = ferrule.build(turned)
    assert [table for _, table in _tables(again)] == [table for _, table in _tables(built)]
    backward = ferrule.build(reverse(shapes._record(text)))
    for sheet, table in _tables(backward):
        assert _broken(sheet, table) == []


# Each case is a strip, the rows of a sheet, and what the table says of each spot. A spot is its
# node, its role and its place. "draw" is the first item to draw the terminal, "again" is a later
# one that draws it too, and "other" is an item whose terminal another item draws, or none does.
CASES: dict[str, tuple[str, str, dict[str, str]]] = {
    "rows that share a wire share the symbol": (
        "A=Bank(8)",
        "P > N / with wire(TB.A): load(R1) / with wire(TB.A, LS2): load(R2)"
        " / with wire(TB.A, LS3): load(R3)",
        {
            "0.0 header 0.0": "draw TB:1",
            "0.1 header 0.0": "draw TB:2",
            "0.2 header 0.0": "other TB:2",
        },
    ),
    "a header draws the terminal that a feed above it names": (
        FOUR,
        "P > N / feed(TB[2]) / with wire(TB[2], LS1): load(R1)",
        {"0.0 end 0": "other TB:2", "0.1 header 0.0": "draw TB:2"},
    ),
    "the first of two feeds draws": (
        FOUR,
        "P > N / feed(TB[2]) / P > N / feed(TB[2])",
        {"0.0 end 0": "draw TB:2", "1.0 end 0": "other TB:2"},
    ),
    "a feed draws the terminal where its line ends, and so does the row that goes on": (
        "A=Bank(6)",
        "P > N / feed(TB[1]) / TB.A > N / with wire(TB[1], LS1): load(R1)",
        {"0.0 end 0": "again TB:1", "1.0 header 0.0": "draw TB:1"},
    ),
    "the first of two feeds of a terminal that a branch goes on from draws it too": (
        "A=Bank(8)",
        "P > N / feed(TB[2]) / feed(TB[2]) / with wire(TB.A, Or(LS1, And(TB[2], LS2))): load(R1)",
        {
            "0.0 end 0": "again TB:2",
            "0.1 end 0": "other TB:2",
            "0.2 header 0.0": "draw TB:1",
            "0.2 header 1.1.0.0": "draw TB:2",
        },
    ),
    # The wire to LS6 starts at TB:3, which no header names.
    "a feed draws a terminal that only the build picks for a branch": (
        "A=Bank(8)",
        "P > N / with wire(TB.A): /     with wire(LS3): load(R1) /     with wire(LS4): load(R2)"
        " /     load(R3) / with wire(TB.A, Or(LS5, LS6)): load(R4) / feed(TB[3])",
        {
            "0.0 header 0.0": "draw TB:1",
            "0.1 header 0.0": "draw TB:2",
            "0.2 end 0": "draw TB:3",
        },
    ),
    # Each terminal has room for one more wire. So the wire from P comes in at TB:1, and the wire
    # to LS3 leaves TB:2.
    "a bank that the row goes on from at another terminal is the end of a line": (
        "A=Bank(2)",
        "TB[2] > N / with wire(TB.A, LS1): load(R1) / load(R2)"
        " / P > N / with wire(Or(LS2, And(TB.A, LS3))): load(R3)",
        {"0.0 header 0.0": "draw TB:1", "1.0 header 0.1.0.0": "again TB:1"},
    ),
    # Each terminal has room for one more wire. So the wire from P comes in at TB:1, and the wire
    # to LS2 leaves TB:2. The wire to LS1 leaves TB:1 through the branch.
    "a row goes on from another terminal of its bank than the branch names": (
        "A=Bank(2)",
        "P > N / with wire(TB.A, Or(And(TB[1], LS1), LS2)): load(R1) / TB[2] > N / load(R2)",
        {"0.0 header 0.0": "draw TB:1", "0.0 header 1.0.0.0": "other TB:1"},
    ),
    # Question (c) of #304 asks how the page shows it.
    "two rows that each bring a wire of their own draw the terminal twice": (
        "A=Bank(6)",
        "P > N / with wire(TB[1], LS1): load(R1) / with wire(TB[3], TB[1], LS2): load(R2)",
        {
            "0.0 header 0.0": "draw TB:1",
            "0.1 header 0.0": "draw TB:3",
            "0.1 header 1.0": "again TB:1",
        },
    ),
    "a feed draws nothing when a row brings its wire into the terminal": (
        "A=Bank(6)",
        "P > N / with wire(TB[1], LS1): load(R1) / with wire(TB[3]):"
        " /     feed(TB[1]) /     with wire(TB[1], LS2): load(R2)",
        {
            "0.0 header 0.0": "draw TB:1",
            "0.1 header 0.0": "draw TB:3",
            "0.1.0 end 0": "other TB:1",
            "0.1.1 header 0.0": "again TB:1",
        },
    ),
    "each branch of an Or has a place of its own": (
        FOUR,
        "P > N / with wire(Or(LS1, And(TB[2], LS2), And(TB[2], LS3))): load(R1)",
        {
            "0.0 header 0.1.0.0": "draw TB:2",
            "0.0 header 0.2.0.0": "other TB:2",
        },
    ),
    "a group has a place for each terminal": (
        FOUR,
        "P > N / with wire(TB[1], LS1): load(R1) / with power(P, N):"
        " /     with wire((TB[1], TB[2])): feed((TB[3], TB[4]))",
        {
            "0.0 header 0.0": "draw TB:1",
            "0.1.0 header 0.0.0": "other TB:1",
            "0.1.0 header 0.1.0": "draw TB:2",
            "0.1.0.0 end 0.0": "draw TB:3",
            "0.1.0.0 end 1.0": "draw TB:4",
        },
    ),
    # TB:4 and TB:5 have room for one more wire each when the wire from P comes in.
    "the branch that goes on from a terminal draws it for the branch that brings its wire": (
        "A=Bank(2), J=Comb(), B=Bank(3)",
        "P > N / with wire(TB.A, LS1): load(R1) / with wire(TB.A, LS2): load(R2)"
        " / with wire(TB.A, LS3): load(R3)"
        " / with wire(Or(And(TB.A, LS4), And(TB.B, LS5))): load(R4) / TB[5] > N / load(R5)",
        {
            "0.0 header 0.0": "draw TB:1",
            "0.1 header 0.0": "draw TB:2",
            "0.2 header 0.0": "draw TB:3",
            "0.3 header 0.0.0.0": "draw TB:4",
            "0.3 header 0.1.0.0": "other TB:4",
        },
    ),
    "a full bank has a symbol for each row that names it": (
        "A=Bank(1)",
        "P > N / with wire(LS1, TB.A, LS2): load(R1) / with wire(LS3, TB.A, LS4): load(R2)"
        " / with wire(LS5, TB.A, LS6): load(R3)",
        {
            "0.0 header 1.0": "draw TB:1",
            "0.1 header 1.0": "draw TB:A",
            "0.2 header 1.0": "again TB:A",
        },
    ),
    "a feed that brings no wire to a bank draws nothing": (
        "A=Bank(4)",
        "P > N / feed(TB[2]) / TB[2] > N / feed(TB.A) / load(R1)",
        {"0.0 end 0": "draw TB:2", "1.0 end 0": "other TB:A"},
    ),
}


def _text(spot: Spot) -> str:
    return f"{'.'.join(map(str, spot.node))} {spot.role} {'.'.join(map(str, spot.place))}"


def _word(table: Claims, spot: Spot) -> str:
    """Return what *table* says of *spot*, in a word of `CASES`."""
    pin, draws = table.spots[spot]
    return "other" if not draws else "draw" if table.owner[pin] == spot else "again"


def _said(text: str) -> dict[str, str]:
    """Return the claims of the table of the one sheet of *text*, written as in `CASES`."""
    built = _build(text)
    assert built.errors == []
    ((_, table),) = _tables(built)
    return {_text(spot): f"{_word(table, spot)} {claim.pin}" for spot, claim in table.spots.items()}


@pytest.mark.parametrize("name", CASES)
def test_the_table_of_a_small_drawing(name: str) -> None:
    strip, rows, expected = CASES[name]
    assert _said(_drawing(strip, _sheets(rows))) == expected


# ── The page ───────────────────────────────────────────────────────────

KINDS = {"terminal", "core", "end"}
"""The kinds of glyph that draw a terminal for an item that names it."""


def _symbols(page: Grid) -> Counter[StripEnd]:
    """Count the symbols of each terminal on *page* that stand for an item."""
    return Counter(
        cell.w.pin
        for cell in page.cells.values()
        if cell.token == "screw" and cell.glyph is not None and cell.w is not None
        if isinstance(cell.w.pin, StripEnd) and page.glyphs[cell.glyph].kind in KINDS
    )


def _different(built: BuiltProject, one_return: bool) -> list[str]:
    """Return each terminal that a page of *built* draws more or fewer times than the table says."""
    found = []
    for sheet, table in _tables(built):
        drawn = _symbols(grid(built, sheet, one_return=one_return))
        asked = Counter(claim.pin for claim in table.spots.values() if claim.draws)
        found += [
            f"{sheet.number} {pin}: {drawn[pin]}, not {asked[pin]}"
            for pin in sorted(drawn.keys() | asked.keys(), key=str)
            if drawn[pin] != asked[pin]
        ]
    return found


@pytest.mark.parametrize(
    ("name", "text", "one_return"), cross(DRAWINGS, {"us": False, "iec": True})
)
def test_the_page_draws_each_terminal_as_often_as_the_table_says(
    name: str, text: str, one_return: bool
) -> None:
    assert _different(_build(text), one_return) == []


@pytest.mark.parametrize(
    "first", [0, *(pytest.param(n, marks=HYPOTHESIS) for n in range(20, 1000, 20))]
)
def test_the_page_of_a_random_bank_draws_each_terminal_as_often_as_the_table_says(
    first: int,
) -> None:
    for seed in range(first, first + 20):
        built = _build(random_banks(seed))
        assert [_broken(sheet, table) for sheet, table in _tables(built)] == [[]] * len(
            built.sheets
        )
        assert _different(built, False) == [], seed


@pytest.mark.parametrize("style", sorted(STYLES))
@pytest.mark.parametrize("name", SHARED)
def test_a_terminal_that_several_items_name_has_one_symbol(name: str, style: str) -> None:
    built = _build(SHARED[name])
    assert built.errors == []
    assert faults(built, STYLES[style]) == []
    ((sheet, _),) = _tables(built)
    drawn = _symbols(grid(built, sheet))
    assert drawn and set(drawn.values()) == {1}


def test_each_terminal_that_a_page_draws_twice_has_a_reason() -> None:
    """The bar draws it again (#304 step 5), or two items each bring a wire of their own (question (c))."""
    for name, (issue, known) in BANK_FAULTS.items():
        assert bool(_again(BANKS[name]) & _twice(known)) == ("question (c)" in issue), name
    for name, known in PROBE_FAULTS.items():
        assert _twice(known) <= _again(SOURCES[name]), name


def _again(text: str) -> set[str]:
    """Return each terminal that a table of *text* draws again."""
    return {
        str(claim.pin)
        for _, table in _tables(_build(text))
        for spot, claim in table.spots.items()
        if _word(table, spot) == "again"
    }


def _twice(known: Sequence[tuple[str, str]]) -> set[str]:
    return {text.split()[0] for kind, text in known if kind == "twice"}


def test_a_feed_of_a_bank_names_the_terminal_that_a_row_brings_the_wire_to() -> None:
    """Issue #245: the feed on sheet B shares the wire of the feed on sheet A, and the bank picks no terminal for it."""
    built = _build(BANKS["bank, a terminal with a feed of its own on another sheet"])
    for _, table in _tables(built):
        ends = [claim.pin for spot, claim in table.spots.items() if spot.role == "end"]
        assert ends == [TerminalId("TB", "1")]
