"""The names at the ends of lines that stand for a place on a figure or on another sheet (#264).

Each such name prints a reference to the place, and the place refers back.
`page_checks.line_end_faults` states the rule. The drawings here have each
kind of name, in each style of `ways.WAYS`.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import replace
from itertools import permutations
from typing import Any

import page_checks
import pytest
import test_shapes as shapes
from crossed import cross
from ways import WAYS

import ferrule
import ferrule.grid.page
from ferrule import xref
from ferrule.built import BuiltProject
from ferrule.grid import nets
from ferrule.grid.boxed import boxed
from ferrule.grid.cells import CUT_KINDS, Grid
from ferrule.grid.compose import grid
from ferrule.grid.page import Package, package
from ferrule.ids import PinId
from ferrule.style import Style

A, B, C = (f'with Sheet("{name}"):\n' for name in "ABC")
ON_A = A + "    with power(L, ret=N), wire(LS1.no, LS2.no): load(R1)\n"
ON_ONE = A + "    with power(L), wire(LS1.no): load(R1)\n"
RETURNED = "    with power(L), wire(LS3.no): load(R2)\n    with power(L, ret=TB[1]), wire(LS4.no): load(R1)\n"
SUPPLY = A + "    with power(L, ret=N): load(PS1)\n"

MADE = {
    "CB": 'Breaker("{0}", poles=3)',
    "LS": 'LimitSwitch("{0}")',
    "M": 'Motor("{0}").pin(Earth, PE)',
    "LT": 'PilotLight("{0}")',
    "OL": 'Overload("{0}").spare("1L1", "2T1", "3L2", "4T2", "5L3", "6T3")',
    "PS": 'PowerSupply("{0}").pin("PE", PE)',
    "T": 'Transformer("{0}", primary="480vac", secondary="24vac")',
    "PX": 'Sensor("{0}")',
    "R": 'ControlRelay("{0}").spare("contact")',
    "RD": 'ControlRelay("{0}", volts="24vdc").spare("contact")',
}

ONE_PIN = {
    "a block from a screw of a switch": (
        ON_A + B + '    with power(LS1["14"], ret=N), wire(LS3.no): load(R2)\n'
    ),
    "a block from the same point by its other screw": (
        ON_A + B + '    with power(LS2["13"], ret=N), wire(LS3.no): load(R2)\n'
    ),
    "a block from the coil of a relay": (
        ON_A + B + '    with power(R1["A1"], ret=N), wire(LS3.no): load(R2)\n'
    ),
    "a block from a branch of an Or": (
        A
        + "    with power(L, ret=N), wire(Or(LS1.no, LS2.no)), wire(LS4.no): load(R1)\n"
        + B
        + '    with power(LS2["14"], ret=N), wire(LS3.no): load(R2)\n'
    ),
    "a block from one pole of three": (
        A
        + "    with power(L1, L2, L3), wire(CB1): load(M1)\n"
        + B
        + '    with power(CB1["4"], ret=N), wire(LS3.no): load(R2)\n'
    ),
    "a load that a pin() returns to an as name": (
        A
        + "    with power(N), wire(LS1.no) as X, wire(LS2.no): feed(TB[1])\n"
        + B
        + RETURNED
        + "R2.pin(Return, X)\n"
    ),
    "a load that a pin() returns to a screw": (
        A
        + "    with power(N), wire(LS1.no): feed(TB[1])\n"
        + B
        + RETURNED
        + 'R2.pin(Return, LS1["14"])\n'
    ),
    "a sensor that a pin() returns to a screw": (
        A
        + "    with power(N), wire(LS1.no): feed(TB[1])\n"
        + B
        + "    with power(L), wire(PX1): load(R2)\n"
        + "    with power(L, ret=TB[1]), wire(LS4.no): load(R1)\n"
        + 'PX1.pin(Return, LS1["14"])\nR2.pin(Return, N)\n'
    ),
    "a right rail that is an as name": (
        A
        + "    with power(N), wire(LS1.no) as X: ...\n"
        + B
        + "    with power(L, ret=X), wire(LS3.no): load(R2)\n"
    ),
    "a right rail that is an as name after a terminal": (
        A
        + "    with power(N), wire(LS1.no, TB[1]) as X: ...\n"
        + B
        + "    with power(L, ret=X), wire(LS3.no): load(R2)\n"
    ),
}
"""Drawings with one name on sheet B that stands for a place on sheet A."""

MORE = {
    "blocks of two sheets from one point": (
        ON_A
        + B
        + '    with power(LS1["14"], ret=N), wire(LS3.no): load(R2)\n'
        + C
        + '    with power(LS2["13"], ret=N), wire(LS4.no): load(R3)\n'
    ),
    "a rail and a block from one as name": (
        A
        + "    with power(N), wire(LS1.no) as X: ...\n"
        + B
        + "    with power(L, ret=X), wire(LS3.no): load(R2)\n"
        + "    with power(X), wire(LS4.no): load(R3)\n"
        + "R3.pin(Return, L)\n"
    ),
    "three poles": (
        A
        + "    with power(L1, L2, L3), wire(CB1): load(M1)\n"
        + B
        + '    with power(CB1["2", "4", "6"]), wire(CB2): load(M2)\n'
    ),
    "eight relays that return to a supply": (
        SUPPLY
        + B
        + "    with power(PS1.pos):\n"
        + "".join(f"        with wire(LS{n}.no): load(RD{n})\n" for n in range(1, 9))
        + "".join(f"RD{n}.pin(Return, PS1.neg)\n" for n in range(1, 9))
    ),
    "a return to the return of a load with a contact": (
        A
        + "    with power(L), wire(LS1.no): load(R1)\nR1.pin(Return, And(LS2.no, N))\n"
        + B
        + '    with power(L), wire(LS3.no): load(R2)\nR2.pin(Return, R1["A2"])\n'
    ),
    "a supply and two sheets on a transformer": (
        A
        + "    with power(L1, L2): load(T1)\n"
        + 'PS1.pin("L", T1["X1"]).pin("N", T1["X2"])\n'
        + B
        + "    with power(PS1.pos, ret=PS1.neg), wire(LS1.no): load(RD1)\n"
        + C
        + '    with power(T1["X1"], ret=T1["X2"]), wire(LS2.no): load(R1)\n'
    ),
    "a sensor that returns to a supply": (
        SUPPLY
        + B
        + "    with power(PS1.pos), wire(PX1): load(RD1)\n"
        + "".join(f"{tag}.pin(Return, PS1.neg)\n" for tag in ("PX1", "RD1"))
    ),
}


SHEETS = {
    "an as name that the sheet later gives to a row of its own": (
        A + "    with power(L, ret=N), wire(LS1.no) as X: load(R1)\n",
        B
        + "    with power(X, ret=N), wire(LS2.no): load(R2)\n"
        + "    with power(L, ret=N), wire(LS3.no) as X: load(R3)\n"
        + "    with power(X, ret=N), wire(LS4.no): load(R4)\n",
    ),
    "a block from a contact in the return of a load": (
        ON_ONE + "R1.pin(Return, And(LS2.no, N))\n",
        B + '    with power(LS2["13"], ret=N), wire(LS3.no): load(R2)\n',
    ),
    "a block from a trip in the return of a load": (
        A + "    with power(L), wire(LS1.no): load(LT1)\nLT1.pin(Return, And(OL1.trip.nc, N))\n",
        B + '    with power(OL1["95"], ret=N), wire(LS3.no): load(R2)\n',
    ),
    "a return to a contact in the return of a load": (
        ON_ONE + "R1.pin(Return, And(LS2.no, N))\n",
        B + '    with power(L), wire(LS3.no): load(R2)\nR2.pin(Return, LS2["13"])\n',
    ),
    "an as name, and the next screw of its point": (
        A + "    with power(L, ret=N):\n        with wire(LS1.no) as X: load(R1)\n",
        B + "    with power(X, ret=N), wire(LS2.no): load(R2)\n",
        C + '    with power(LS2["13"], ret=N), wire(LS3.no): load(R3)\n',
    ),
    "an as name after another one on its point": (
        A
        + '    with power(LS1["14"]), wire(TB[1]) as W: ...\n'
        + "    with power(L, ret=N):\n        with wire(LS1.no) as X: load(R1)\n"
        + "    with power(W, ret=N), wire(LS4.no): load(R4)\n",
        B + "    with power(X, ret=N), wire(LS2.no): load(R2)\n",
        C + '    with power(LS1["14"], ret=N), wire(LS3.no): load(R3)\n',
    ),
    "an as name after two contacts, and the screw between them": (
        A + "    with power(L, ret=N):\n        with wire(And(LS1.no, LS2.no)) as X: load(R1)\n",
        B + "    with power(X, ret=N), wire(LS3.no): load(R2)\n",
        C + '    with power(LS1["14"], ret=N), wire(LS4.no): load(R3)\n',
    ),
    "an as name, and its own screw": (
        A + "    with power(L, ret=N):\n        with wire(LS1.no) as X: load(R1)\n",
        B + "    with power(X, ret=N), wire(LS2.no): load(R2)\n",
        C + '    with power(LS1["14"], ret=N), wire(LS3.no): load(R3)\n',
    ),
    "an as name and its own screw on one sheet": (
        A + "    with power(L, ret=N):\n        with wire(LS1.no) as X: load(R1)\n",
        B + "    with power(X, ret=N): load(R2)\n" + '    with power(LS1["14"], ret=N): load(R3)\n',
    ),
    "returns to an as name and to its own screw on one sheet": (
        A + "    with power(N), wire(LS1.no) as X: load(R1)\nR1.pin(Return, L)\n",
        B + "    with power(L, ret=X): load(R2)\n" + '    with power(L, ret=LS1["14"]): load(R3)\n',
    ),
    "an as name in an or of another sheet": (
        A + "    with power(L, ret=N):\n        with wire(LS1.no) as X: load(R1)\n",
        B + "    with power(L, ret=N), wire(Or(X, LS3.no)): load(R2)\n",
    ),
    "an as name in an and in an or, and a block from it": (
        A + "    with power(L, ret=N):\n        with wire(LS1.no) as X: load(R1)\n",
        B + "    with power(L, ret=N), wire(Or(LS3.no, And(X, LS4.no))): load(R2)\n",
        C + "    with power(X, ret=N), wire(LS5.no): load(R3)\n",
    ),
    "screw after screw": (
        ON_ONE + "R1.pin(Return, N)\n",
        B + '    with power(LS1["14"], ret=N), wire(LS2.no): load(R2)\n',
        C + '    with power(LS2["13"], ret=N), wire(LS3.no): load(R3)\n',
    ),
    "a right rail that is an as name, and a rail from its load": (
        A + "    with power(N), wire(LS1.no) as X: ...\n",
        B + "    with power(L, ret=X), wire(LS2.no): load(R2)\n",
        C + '    with power(L, ret=R2["A2"]), wire(LS3.no): load(R3)\n',
    ),
    "a return to the return of another load": (
        A + "    with power(N), wire(LS1.no): feed(TB[1])\n",
        B + '    with power(L), wire(LS2.no): load(R2)\nR2.pin(Return, LS1["14"])\n',
        C
        + "    with power(L), wire(LS3.no): load(R3)\n    with power(L, ret=TB[1]), wire(LS4.no): load(R1)\n"
        + 'R3.pin(Return, R2["A2"])\n',
    ),
    "one screw of each of three rows": (
        A
        + "".join(f"    with power(L{n}, ret=N), wire(LS{n}.no): load(R{n})\n" for n in (1, 2, 3)),
        B + '    with power(LS1["14"], LS2["14"], LS3["14"]), wire(CB2): load(M2)\n',
    ),
}
"""The sheets of drawings where a point runs over several sheets, or a return has a contact."""


def filler(first: int, line: str = "L", back: str = "N") -> str:
    """Return rows that fill most of a page in each style, with the lights LT*first* and up."""
    lights = range(first, first + 12)
    return "".join(f"    with power({line}, ret={back}): load(LT{n})\n" for n in lights)


def on_one_sheet(rows: str) -> str:
    """Return *rows* with the rows of every sheet on one sheet, and a `filler()` between two sheets.

    A `.pin()` closes the sheet, so each one comes after the last row.
    """
    first, *others = re.split(r'with Sheet\("\w+"\):\n', rows)[1:]
    rails = ("L1", "N" if "ret=N" in rows else "L2") if "power(L1" in rows else ("L", "N")
    filled = [filler(20 * k, *rails) + other for k, other in enumerate(others, 1)]
    lines = "".join((first, *filled)).splitlines(keepends=True)
    inside = [line for line in lines if line.startswith(" ")]
    return A + "".join((*inside, *(line for line in lines if not line.startswith(" "))))


LONG = {
    name: on_one_sheet("".join(rows))
    for name, rows in (*ONE_PIN.items(), *MORE.items(), *SHEETS.items())
}


def orders(sheets: Sequence[str]) -> Iterator[str]:
    """Yield the text of *sheets* in each order that names X only after its row."""
    for order in permutations(sheets):
        text = "".join(order)
        first = re.search(r"(as )?\bX\b", text)
        if first is None or first[1]:
            yield text


def recorded(rows: str) -> BuiltProject:
    """Return the build of a drawing with *rows*, which declares only what *rows* use."""
    used = set(re.findall(r"\w+", rows))
    made = [(tag, re.fullmatch(r"([A-Z]+)\d+", tag)) for tag in sorted(used)]
    # A load from L1 to N needs the two on one supply.
    supplies = ['L, N = Rail.supply("L", neutral="N", volts="120vac")']
    if "L1" in used and "L" in used:
        supplies.append('L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")')
    elif "L1" in used:
        supplies = [
            'L1, L2, L3, N = Rail.supply("L1", "L2", "L3", neutral="N", volts="480y/277vac")'
        ]
    lines = [
        "from ferrule import *",
        "from ferrule.hardware.generic import *",
        *supplies,
        'PE = Rail.earth("PE")',
        'with Location("Main"):',
        *(f"    {tag} = {MADE[m[1]].format(tag)}" for tag, m in made if m and m[1] in MADE),
        *(['    TB = Strip("TB", T=Terminals(1))'] if "TB" in used else []),
    ]
    return ferrule.build(shapes._record("\n".join(lines) + "\n" + rows))


def drawn(rows: str, style: Style) -> Package:
    """Return the package of a drawing with *rows* (`recorded`).

    Assert that the pages pass every check, and that no finding is an error or a warning. Only
    `screw-full` is allowed, because several blocks start at one screw here.
    """
    built = recorded(rows)
    found = package(built, style)
    findings = (*built.findings, *found.findings)
    said = [f.concise() for f in findings if f.level != "info" and f.code != "screw-full"]
    assert said == []
    assert page_checks.package_faults(built, found, style) == []
    return found


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize("rows", ONE_PIN.values(), ids=ONE_PIN)
def test_a_name_and_the_place_on_another_sheet_refer_to_each_other(rows: str, style: Style) -> None:
    first, second = drawn(rows, style).pages
    arrows = [end for end in page_checks.line_ends(first) if end.words]
    names = [end for end in page_checks.line_ends(second) if end.words]
    assert len(arrows) == len(names) == 1
    assert arrows[0].words == (xref.cite(names[0].at, style),)
    assert names[0].words == (xref.cite(arrows[0].at, style),)


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize("rows", MORE.values(), ids=MORE)
def test_each_of_several_names_refers_to_its_place(rows: str, style: Style) -> None:
    drawn(rows, style)


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize("sheets", SHEETS.values(), ids=SHEETS)
def test_each_name_cites_its_own_pin_in_each_order_of_the_sheets(
    sheets: tuple[str, ...], style: Style
) -> None:
    for rows in orders(sheets):
        for page in drawn(rows, style).pages:
            for end in page_checks.line_ends(page):
                own = f"({page.label}-"
                assert not any(word.startswith(own) for word in end.words), (end.text, end.words)


@pytest.mark.parametrize(("rows", "style"), cross(LONG, WAYS))
def test_a_name_and_the_place_on_another_page_of_the_sheet_refer_to_each_other(
    rows: str, style: Style
) -> None:
    """A name on a later page had no reference to the pin on an earlier page (issue 623)."""
    pages = drawn(rows, style).pages
    assert len(pages) > 1
    for page in pages:
        # A text for a pin that a figure draws cites the figure on every page.
        figured = {figure.device for each in pages for figure in each.figures}
        for end in page_checks.line_ends(page):
            here = [word for word in end.words if word.startswith(f"({page.label}-")]
            assert here == [] or {pin.tag for pin in end.pins} & figured, (end.text, end.words)


FROM_A_COIL = """\
    with power(L, ret=N), wire(LS1.no): load(R1)
{}\
    with power(R1["A1"], ret=N), wire(LS2.no): load(R2)
"""


def test_a_block_from_a_pin_on_an_earlier_page_cites_its_arrow() -> None:
    first, second = drawn(A + FROM_A_COIL.format(filler(10)), WAYS["us"]).pages
    (arrow,) = [end for end in page_checks.line_ends(first) if end.words]
    (name,) = [end for end in page_checks.line_ends(second) if end.words]
    assert (arrow.text, name.text) == ("1", "R1 A1")
    assert arrow.words == (xref.cite(name.at, WAYS["us"]),)
    assert name.words == (xref.cite(arrow.at, WAYS["us"]),)


@pytest.mark.parametrize("between", ["", 'with Sheet("B"):\n'], ids=["one sheet", "two sheets"])
def test_each_of_two_as_names_at_one_pin_cites_its_own_arrow(between: str) -> None:
    """An `Or` with one name as both branches puts its own name on the same pin."""
    rows = """\
    with power(L, ret=N):
        with wire(LS1.no) as X: load(R1)
    with power(L, ret=N):
        with wire(Or(X, X)) as Y: ...
{}\
    with power(X, ret=N), wire(LS2.no): load(R2)
    with power(Y, ret=N), wire(LS3.no): load(R3)
"""
    built = recorded(A + rows.format(between or filler(10)))
    codes = [f.code for f in built.findings if f.level != "info"]
    assert codes == ["screw-full", "branch-twice"]
    first, second = package(built, WAYS["us"]).pages
    ends = [end for end in page_checks.line_ends(first) if end.text in ("X", "Y") and end.words]
    cited = {end.text: end.words for end in ends}
    here = {end.text: xref.cite(end.at, WAYS["us"]) for end in page_checks.line_ends(second)}
    assert cited == {"X": (here["X"],), "Y": (here["Y"],)}


@pytest.mark.parametrize("before", range(6, 12))
def test_an_added_arrow_and_its_row_stay_on_one_page(before: int) -> None:
    """The row comes last on its page, or the arrow has no room below it and the two move on."""
    lights = "".join(f"    with power(L, ret=N): load(LT{n})\n" for n in range(30, 30 + before))
    pages = drawn(A + lights + FROM_A_COIL.format(""), WAYS["us"]).pages
    for page in pages:
        grid = page.placed.grid
        rows = {port.pin for cell in grid.cells.values() for port in cell.ports}
        for end in page_checks.line_ends(page):
            if end.glyph is not None and grid.glyphs[end.glyph].kind == "arrow":
                assert PinId("R1", "A1") in rows
                assert end.words


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_two_as_names_at_one_terminal_need_no_reference_on_its_page(style: Style) -> None:
    built = recorded(
        A
        + "    with power(L, ret=N):\n        with wire(TB[1]) as X:\n"
        + "            with wire(Or(X, X)) as Y: ...\n"
        + "    with power(Y, ret=N): load(R2)\n"
    )
    found = package(built, style)
    (only,) = found.pages
    assert [end.text for end in page_checks.line_ends(only) if end.words] == []
    assert page_checks.package_faults(built, found, style) == []


def test_a_sheet_that_needs_many_arrows_settles(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each arrow takes room, so the next cut can part another name from its pin.

    `package()` makes as many of these cuts as it needs.
    """
    again: list[int] = []
    real = ferrule.grid.page._composed_again

    def counted(*given: Any) -> dict[int, Grid]:
        found = real(*given)
        again.append(len(found))
        return found

    first = [f"    with power(L, ret=N), wire(LS{n}.no): load(R{n})\n" for n in range(8)]
    second = [
        f'    with power(R{n}["A1"], ret=N), wire(LS{n + 8}.no): load(R{n + 8})\n' for n in range(8)
    ]
    built = recorded(A + "".join(first + second))
    monkeypatch.setattr(ferrule.grid.page, "_composed_again", counted)

    found = package(built, WAYS["us"])
    assert len(again) > 2
    assert [f.concise() for f in found.findings if f.level != "info"] == []
    assert page_checks.package_faults(built, found, WAYS["us"]) == []


def test_a_name_on_a_sheet_of_one_page_has_no_reference_and_no_arrow() -> None:
    """A sheet that takes one page from the first cut has no arrow for its own names.

    A sheet of several pages can have a name, its pin and an arrow on one page
    (`ferrule.grid.page.package`).
    """
    (page,) = drawn(A + FROM_A_COIL.format(""), WAYS["us"]).pages
    assert page.placed.grid.crossed == frozenset()
    assert [end.text for end in page_checks.line_ends(page) if end.words] == []
    assert "arrow" not in {glyph.kind for glyph in page.placed.grid.glyphs}


def test_an_as_name_cites_one_arrow_when_its_point_goes_on_to_a_third_sheet() -> None:
    pages = drawn("".join(SHEETS["an as name, and the next screw of its point"]), WAYS["us"]).pages
    said = [[(e.text, len(e.words)) for e in page_checks.line_ends(p) if e.words] for p in pages]
    assert said == [[("X", 1)], [("X", 1), ("1", 1)], [("LS2", 1)]]


def test_an_as_name_stands_for_the_screw_at_the_end_of_its_row() -> None:
    first, *_ = drawn("".join(SHEETS["an as name, and its own screw"]), WAYS["us"]).pages
    assert [(e.text, len(e.words)) for e in page_checks.line_ends(first) if e.words] == [("X", 2)]


def test_rows_of_their_own_have_an_arrow_each() -> None:
    first, _ = drawn("".join(SHEETS["one screw of each of three rows"]), WAYS["us"]).pages
    said = [(e.text, len(e.words)) for e in page_checks.line_ends(first) if e.words]
    assert said == [("1", 1), ("2", 1), ("3", 1)]


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_a_stub_stands_for_no_pin_that_only_another_sheet_wires(style: Style) -> None:
    """The stub of PX1 on sheet B goes to PS1, and not to LS2 on sheet C.

    No sheet draws the pin of PX1 in a row. So sheet C has a `page-mismatch` with or without the
    references.
    """
    sheets = (
        SUPPLY,
        B + "    with power(PS1.pos), wire(PX1): load(RD1)\n",
        C + '    with power(PX1["BU"]), wire(LS2.no): load(RD2)\n',
    )
    pins = "".join(f"{tag}.pin(Return, PS1.neg)\n" for tag in ("PX1", "RD1"))
    for rows in orders(sheets):
        built = recorded(rows + pins + "RD2.pin(Return, PS1.pos)\n")
        found = package(built, style)
        (warning,) = (f for f in found.findings if f.level != "info")
        assert "the wire from PS1:- to PX1:BU is not drawn from end to end" in warning.concise()
        assert page_checks.package_faults(built, found, style) == []


ON_CONTROL = '    with power(T1["X1"], ret=T1["X2"]), wire(LS1.no): load(R1)\n'


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize(
    "on",
    ["", B, B + "    with power(L), wire(LS2.no): load(LT2)\n" + C],
    ids=["same sheet", "second sheet", "third sheet"],
)
@pytest.mark.parametrize("pins", [("PS1:L", "PS1:N"), ("LT1:X1", "LT1:X2")], ids=["supply", "lamp"])
def test_a_wire_to_a_figure_has_one_arrow(pins: tuple[str, str], on: str, style: Style) -> None:
    """The arrow in the row on the point gives the pin, so the arrow at T1 does not."""
    rows = A + "    with power(L1, L2): load(T1)\n" + on + ON_CONTROL
    for pin, output in zip(pins, ("X1", "X2"), strict=True):
        tag, name = pin.split(":")
        rows += f'{tag}.pin("{name}", T1["{output}"])\n'
    rows += "LT2.pin(Return, N)\n" if "LT2" in rows else ""
    if "PS1" in rows:
        rows += 'with Sheet("D"):\n    with power(PS1.pos, ret=PS1.neg), wire(LS3.no): load(RD1)\n'
    ends = [end for page in drawn(rows, style).pages for end in page_checks.line_ends(page)]
    given = [str(pin) for end in ends for pin in end.pins if str(pin) in pins]
    assert sorted(given) == sorted(pins)


@pytest.mark.parametrize("starts", ["X, Y", 'LS1["14"], LS2["14"]'], ids=["names", "screws"])
def test_the_check_of_a_sheet_finds_two_arrows_with_each_other_s_pin(starts: str) -> None:
    rows = A + "".join(
        f"    with power(L, ret=N):\n        with wire(LS{n}.no) as {name}: load(R{n})\n"
        for n, name in ((1, "X"), (2, "Y"))
    )
    rows += B + "".join(
        f"    with power({start}, ret=N), wire(LS{n}.no): load(R{n})\n"
        for n, start in enumerate(starts.split(", "), 3)
    )
    built = boxed(recorded(rows))[0]
    sheet = built.sheets[0]
    found = grid(built, sheet)
    assert nets.check(found, built, sheet) == []
    first, last = (glyph for glyph in found.glyphs if glyph.cites)
    other = {id(first): last.cites, id(last): first.cites}
    glyphs = tuple(replace(each, cites=other.get(id(each), ())) for each in found.glyphs)
    faults = nets.check(replace(found, glyphs=glyphs), built, sheet)
    assert [(fault.kind, fault.text) for fault in faults] == [
        ("misnamed", "the arrow of LS2:14"),
        ("misnamed", "the arrow of LS1:14"),
    ]


def test_the_poles_that_a_block_starts_from_share_an_arrow() -> None:
    first, second = drawn(MORE["three poles"], WAYS["us"]).pages
    (arrow,) = (end for end in page_checks.line_ends(first) if end.words)
    assert arrow.text == "1, 2, 3"
    assert len(arrow.words) == 3
    assert [end.words for end in page_checks.line_ends(second) if end.words]


def test_a_name_whose_two_ends_stand_on_one_page_prints_no_reference() -> None:
    rows = (
        A
        + "    with power(L, ret=N):\n        with wire(LS1.no) as X: load(R1)\n"
        + "    with power(X, ret=N), wire(LS3.no): load(R2)\n"
    )
    (page,) = drawn(rows, WAYS["us"]).pages
    assert [end.words for end in page_checks.line_ends(page) if end.text == "X"] == [(), ()]


TOO_LONG = {"us": 17, "iec": 9, "iec-level": 17, "us-upright": 9}
"""The number of breakers in a row that is a little too long for one page, for each style of `WAYS`."""

AFTER_THE_BREAKERS = {
    "two names inside": ("            with power(X, Z): load(T1)\n", ""),
    "three names inside": ("            with power(X, Y, Z): load(M2)\n", ""),
    "a second motor": ("            load(M2)\n", ""),
    "two names in the next block": ("    with power(X, Z): load(T1)\n", "XZ"),
    "three names in the next block": ("    with power(X, Y, Z): load(M2)\n", "XYZ"),
}
"""What stands after the load of a row of breakers, and the names in it that refer to the other page."""


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize(("after", "refer"), AFTER_THE_BREAKERS.values(), ids=AFTER_THE_BREAKERS)
def test_a_cut_through_a_row_keeps_the_names_at_its_end(after: str, refer: str, way: str) -> None:
    """The wires after the last breaker have the numbers X, Y and Z, and the `as` names are the same.

    So the cut prints texts that read as the names, and stand for no pin.
    """
    breakers = ", ".join(f"CB{n}" for n in range(1, TOO_LONG[way] + 1))
    rows = (
        A
        + "    with power(L1, L2, L3):\n"
        + f'        with wire({breakers}("X,Y,Z")) as (X, Y, Z):\n'
        + "            load(M1)\n"
        + after
        + ('T1.spare("X1", "X2")\n' if "T1" in after else "")
    )
    pages = drawn(rows, WAYS[way]).pages
    assert len(pages) == 2
    for page in pages:
        assert any(glyph.kind in CUT_KINDS for glyph in page.placed.grid.glyphs)
        assert [end.text for end in page_checks.line_ends(page) if end.words] == [*refer]


FROM_X = "    with power(X, ret=N), wire(LS{0}.no): load(R{0})\n"
X_ON_TWO_SHEETS = (
    A + "    with power(L, ret=N), wire(LS1.no) as X: load(R1)\n" + FROM_X.format(2),
    B + "    with power(L, ret=N), wire(LS3.no) as X: load(R3)\n" + FROM_X.format(4),
    C + FROM_X.format(5),
)


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
@pytest.mark.parametrize(
    "sheets", [X_ON_TWO_SHEETS, X_ON_TWO_SHEETS[::2]], ids=["other X", "own X"]
)
def test_the_check_finds_a_wrong_reference_that_both_ends_print(
    sheets: tuple[str, ...], style: Style, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The X at the start of a block cites the arrow of another X, or its own one in plain view."""
    built = recorded("".join(sheets))
    found = package(built, style)
    assert page_checks.package_faults(built, found, style) == []
    real = page_checks.line_ends
    ends = [(page, end) for page in found.pages for end in real(page) if end.text == "X"]
    arrows = [(p, e) for p, e in ends if e.glyph is not None and e.words]
    first = found.pages[0]
    text = next(end for page, end in ends if page is first and not end.words)
    # The arrow of the sheet before the last one is the one that the last sheet cites.
    page, arrow = [(p, e) for p, e in arrows if p is not found.pages[-1]][-1]
    changed = {
        (first.label, text.glyph): (*text.words, xref.cite(arrow.at, style)),
        (page.label, arrow.glyph): (*arrow.words, xref.cite(text.at, style)),
    }

    def wrong(page: Any) -> list[page_checks.LineEnd]:
        return [
            replace(end, words=changed.get((page.label, end.glyph), end.words))
            for end in real(page)
        ]

    monkeypatch.setattr(page_checks, "line_ends", wrong)
    said = page_checks.line_end_faults(built, found, style)
    assert any(each.startswith("extra: X on page") for each in said), said


# Hypothesis found these three. Each has a wiring error that joins an `as` name to a rail.
NAMES_ON_RAILS = (
    """with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(CB7) as T2: ...
    with power(T1):
        with wire(CB2, CB3, TB[1, 2, 3]) as Z1_LATCHED:
            with wire(Or(T1, TB[4, 5, 6], Or(CB4, And(CB5, CB6))), TB[7, 8, 9]):
                load(MTR1)
                with wire(LS1.no) as Z2:
                    load(MTR2)
                    load(MTR3)
        with wire(Or(T2, And(Or(And(T1, CB8), CB9), TB[10, 11, 12]), And(T1, TB[13, 14, 15]))) as Z3: ...
    with power(T1):
        with wire(Or(T2, CB10)):
            load(MTR7)
    with power(Z2): load(MTR4)
    with power(Z1_LATCHED): load(MTR5)
    with power(Z3): load(MTR6)
""",
    """with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB3) as T1: ...
    with power(L1, L2, L3):
        with wire(CB4) as T2: ...
    with power(L1, L2, L3):
        with wire(CB9) as T3: ...
    with power(L1, L2, L3):
        with wire(Or(Or(CB1, CB2), T1, T1), TB[1, 2, 3], Or(And(Or(And(T2, CB5), CB6), Or(CB7, CB8)), T3, T3)) as Z1: ...
        with wire(Or(Or(CB10, CB11, And(CB12, CB13)), T3, And(TB[4, 5, 6], TB[7, 8, 9])), Or(And(T3, Or(T1, T1)), CB14)):
            load(MTR2)
        with wire(CB15) as Z2: ...
    with power(Z1): load(MTR1)
    with power(Z2): load(MTR3)
""",
    """with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(CB8) as T2: ...
    with power(L1, L2, L3):
        with wire(CB13) as T3: ...
    with power(L1, L2, L3):
        with wire(CB15) as T4: ...
    with power(T1):
        with wire(CB2, CB3):
            load(MTR1)
            with wire(Or(And(T1, CB4), And(CB5, Or(CB6, CB7)), And(T1, T2))) as Z1:
                load(MTR2)
                with wire(CB9):
                    load(MTR3)
                    load(MTR4)
                    with power(L1, L2, L3): load(MTR5)
                with wire(CB10):
                    load(MTR6)
                    load(MTR7)
        with wire(CB11) as Z2:
            load(MTR9)
            with wire(CB12, Or(T3, Z2, CB14), Or(T1, T4)) as Z3:
                load(MTR10)
                load(MTR11)
    with power(Z1): load(MTR8)
    with power(Z3): load(MTR12)
""",
)


@pytest.mark.parametrize("style", ["us", "iec"])
@pytest.mark.parametrize("rows", NAMES_ON_RAILS, ids=["both-ends", "two-pages", "in-plain-view"])
def test_a_name_that_an_error_puts_on_a_rail_may_refer_to_its_arrow(rows: str, style: str) -> None:
    """Such a name may print a true reference to its arrow, or none when the arrow is on its page."""
    tags = dict.fromkeys(re.findall(r"\b(?:CB|MTR|LS)\d+\b", rows))
    made = {
        "CB": 'Breaker("{}", poles=3)',
        "MTR": 'Motor("{}").pin(Earth, PE)',
        "LS": 'LimitSwitch("{}")',
    }
    lines = [
        "from ferrule import *",
        "from ferrule.hardware.generic import *",
        'L1, L2, L3 = Rail.supply("L1", "L2", "L3")',
        'PE = Rail.earth("PE")',
        'with Location("Main"):',
        *(f"    {tag} = {made[tag.rstrip('0123456789')].format(tag)}" for tag in tags),
        '    TB = Strip("TB", T=Terminals(15, wires=4))',
    ]
    built = ferrule.build(shapes._record("\n".join(lines) + "\n" + rows))
    assert any(f.level == "error" for f in built.findings)
    found = package(built, WAYS[style])
    assert page_checks.package_faults(built, found, WAYS[style]) == []
