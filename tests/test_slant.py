"""A page draws the wire to each later row of a `chain()` with a slant, and no dot.

The wire leaves the line of the row before, right before the first symbol of the rows, for each
kind of row. test_chain.py tests the wires.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from test_chain import CHAINED, STAR, drawing, page_faults
from test_strips import build_any
from ways import WAYS

from ferrule.built import BuiltProject
from ferrule.grid.draw import cell as drawn
from ferrule.grid.layers import AtLead
from ferrule.grid.overlaps import overlaps
from ferrule.grid.page import package
from ferrule.grid.placed import Placed
from ferrule.scene import Circle, Line
from ferrule.style import Style

STYLES = pytest.mark.parametrize("way", WAYS)
LOADS = "with power(P), wire(LS1.no), chain():\n"
MOTORS = (
    'L1, L2, L3, PE = *Rail.supply("L1", "L2", "L3", volts="480vac"), Rail.earth("PE")\n'
    'C1 = Contactor("C1").spare("coil")\n'
    'M1, M2, M3 = (Motor(f"M{n}").pin(Earth, PE) for n in (1, 2, 3))'
)
THREE = MOTORS + '\nC2, C3 = (Contactor(f"C{n}").spare("coil") for n in (2, 3))'
FIELD = (
    'FIELD = Location("Field")\nwith FIELD:\n'
    '    PL5, PL6 = (PilotLight(f"PL{n}", color="red").pin(Return, N1) for n in (5, 6))'
)
TAGS = (
    'PL1 = PilotLight("PL1", "Reset needed for the whole conveyor", color="red").pin(Return, N1)\n'
    'LONGTAG12 = ControlRelay("LONGTAG12").pin(Return, N1).spare("contact")'
)
CARD = (
    'from ferrule.hardware.automationdirect import *\nPE = Rail.earth("PE")\n'
    'PLC2 = C0_10DD2E_D("PLC2").pin(Earth, PE).pin("C1", N1)\n'
    'PLC2.spare("X3", "X4", "C2", "X6", "X7", "X8", "24vdc", "0V", "ETH")\n'
    'PLC2.spare("V1", "Y1", "Y2", "Y3", "Y4", "V2", "Y5", "Y6", "C0")'
)
CABLED = CARD.replace('"X6"', '"X5", "X6"') + (
    '\nZL2 = ZL_RTB20("ZL2").mount([ZL_C0_CBL20(), PLC2])'
)


@dataclass(frozen=True)
class Kind:
    """The rows of a sheet, the `.pin()` lines and devices of their own, and the lines that go to a later row of a chain."""

    rows: str
    links: int
    pins: str = ""


KINDS = {
    "loads": Kind(CHAINED, 2),
    "contacts under power": Kind(
        "with power(P), chain():\n    with wire(LS1.no): load(R1)\n"
        "    with wire(LS2.no): load(R2)\n    with wire(LS3.no): load(R3)",
        2,
    ),
    "an Or in each row": Kind(
        "with power(P), wire(LS4.no), chain():\n"
        "    with wire(Or(LS1.no, K1.contact), K2.contact): load(R1)\n"
        "    with wire(Or(LS2.no, K3.contact), LS3.no): load(R2)",
        3,
    ),
    "an Or between two loads": Kind(
        "with power(P), chain():\n    load(R1)\n"
        "    with wire(Or(LS1.no, LS2.no, LS3.no)): load(R2)\n    load(R3)",
        4,
    ),
    "loads with three lines": Kind(
        "with power(L1, L2, L3), wire(C1), chain():\n    load(M1)\n    load(M2)\n    load(M3)",
        6,
        MOTORS,
    ),
    "contactors": Kind(
        "with power(L1, L2, L3), chain():\n    with wire(C1): load(M1)\n"
        "    with wire(C2): load(M2)\n    with wire(C3): load(M3)",
        6,
        THREE,
    ),
    "terminals": Kind(
        LOADS + "    with wire(TB1[7]): load(R1)\n    with wire(TB1[8]): load(R2)", 1
    ),
    "a load above a contact": Kind(LOADS + "    load(R1)\n    with wire(LS2.no): load(R2)", 1),
    "a contact above a load": Kind(
        LOADS + "    with wire(LS2.no):\n        load(R2)\n        load(R3)\n    load(R1)", 1
    ),
    "a chain in a chain": Kind(
        LOADS + "    load(R1)\n    with chain():\n        load(R2)\n        load(R3)\n    load(R4)",
        3,
    ),
    "two chains on one screw": Kind(
        "with power(P), wire(LS1.no):\n    with chain():\n        load(R1)\n        load(R2)\n"
        "    with chain():\n        load(R3)\n        load(R4)",
        2,
    ),
    "the inputs of a card": Kind(
        LOADS + "    sense(PLC2.x[1])\n    sense(PLC2.x[2])\n    sense(PLC2.x[5])", 2, CARD
    ),
    "inputs behind a cable": Kind(
        LOADS + "    sense(PLC2.x[1])\n    sense(PLC2.x[2])\n    load(R1)", 2, CABLED
    ),
    "a long tag": Kind(LOADS + "    load(LONGTAG12)\n    load(PL1)\n    load(R3)", 2, TAGS),
    "a color": Kind(CHAINED.replace("LS1.no", 'LS1.no("14", color="BLU")'), 2),
    "three colors": Kind(
        'with power(L1, L2, L3), wire(C1("4,5,6", color="BRN,ORG,YEL")), chain():\n'
        "    load(M1)\n    load(M2)\n    load(M3)",
        6,
        MOTORS,
    ),
    "a box around some loads": Kind(LOADS + "    load(PL5)\n    load(R3)\n    load(PL6)", 2, FIELD),
}
"""A drawing for each kind of row that a `chain()` can hold, and for each thing that stands in the way of a link."""


def build(tmp_path: Path, rows: str, pins: str = "") -> BuiltProject:
    return build_any(tmp_path, drawing(rows, pins))[1]


def sheet(built: BuiltProject, style: Style, label: str = "2") -> list[Placed]:
    """Return each page of the sheet *label*."""
    pages = (p for p in package(built, style).pages if p.label.partition(".")[0] == label)
    return [page.placed for page in pages if page.placed is not None]


def slants(page: Placed) -> list[tuple[int, int]]:
    return [at for at, cell in page.grid.cells.items() if cell.slant]


def dots(page: Placed) -> list[tuple[int, int]]:
    """Return each cell of bare wire with a dot."""
    return [
        at
        for at, cell in page.grid.cells.items()
        if cell.glyph is None and any(isinstance(shape, Circle) for shape in drawn(page, *at))
    ]


@STYLES
@pytest.mark.parametrize("kind", KINDS)
def test_each_link_has_a_slant_and_no_dot(tmp_path: Path, kind: str, way: str) -> None:
    case = KINDS[kind]
    built = build(tmp_path, case.rows, case.pins)
    assert built.errors == []
    (page,) = sheet(built, WAYS[way])
    assert len(slants(page)) == case.links
    assert set(slants(page)).isdisjoint(dots(page))
    assert overlaps(page) == []
    for at in slants(page):
        bent = [
            s for s in drawn(page, *at) if isinstance(s, Line) and s.x1 != s.x2 and s.y1 != s.y2
        ]
        assert len(bent) == 1, at


@pytest.mark.parametrize("kind", KINDS)
def test_a_page_with_a_link_has_no_false_line(tmp_path: Path, kind: str) -> None:
    assert page_faults(build(tmp_path, KINDS[kind].rows, KINDS[kind].pins)) == []


@STYLES
def test_the_slant_ends_at_the_symbol(tmp_path: Path, way: str) -> None:
    """The lane stands at the pin. The slant goes over the lead of the coil, for a grid unit or to its ink."""
    (page,) = sheet(build(tmp_path, CHAINED), WAYS[way])
    for track, column in slants(page):
        glyph = page.grid.cells[track, column + 1].glyph
        assert glyph is not None
        coil = page.glyphs[glyph]
        pin = coil.pin("in", 0)
        assert pin is not None
        start = page.flow.along(pin.x, pin.y)
        assert page.columns[column].mid == pytest.approx(start)
        _, end = page.arms(track, column)[-1]
        assert page.flow.along(*end) == pytest.approx(start + min(coil.lead(0), page.style.grid))


def test_the_tag_of_a_coil_stands_beside_it_on_an_upright_page(tmp_path: Path) -> None:
    """The name of the pin stands over the links, and the tag under them."""
    (page,) = sheet(build(tmp_path, CHAINED), WAYS["iec"])
    lane = next(page.middle(*at)[1] for at in slants(page))
    texts = [(page.entries[put.entry].text, text.y) for put in page.puts for text in put.texts]
    names = [y for text, y in texts if text == "A1"]
    tags = [y for text, y in texts if text in ("R1", "R2", "R3")]
    assert len(names) == len(tags) == 3
    assert max(names) < lane < min(tags)


@STYLES
def test_the_first_line_of_a_chain_prints_the_wire_number(tmp_path: Path, way: str) -> None:
    (page,) = sheet(build(tmp_path, CHAINED), WAYS[way])
    numbers = [e.at.glyph for e in page.entries if isinstance(e.at, AtLead) and e.text == "1"]
    assert [page.grid.glyphs[glyph].text for glyph in numbers] == ["R1"]


@STYLES
def test_a_rail_keeps_its_dot_beside_a_chain(tmp_path: Path, way: str) -> None:
    """The next block under `power(P)` joins the rail, and not the links."""
    chain = KINDS["contacts under power"].rows
    more = "\nwith power(P):\n    with wire(LS4.no): load(R4)\n    with wire(K1.contact): load(R5)"
    built = build(tmp_path, chain + more)
    (page,) = sheet(built, WAYS[way])
    assert len(slants(page)) == 2
    first = min(column for _, column in slants(page))
    # The rail has a dot at each of its rows but the last.
    assert len([at for at in dots(page) if at[1] < first]) == 2
    assert page_faults(built) == []


@STYLES
def test_an_arrow_to_another_sheet_stays_clear_of_the_links(tmp_path: Path, way: str) -> None:
    rows = (
        "with power(P), wire(K1.contact) as RUN: ...\nwith power(P), wire(K2.contact), chain():\n"
        "    load(R2)\n    load(R3)\n    load(R4)\nwith power(RUN): load(R1)"
    )
    text = drawing(rows).replace(
        "\n    with power(RUN)", '\nwith Sheet("Two"):\n    with power(RUN)'
    )
    built = build_any(tmp_path, text)[1]
    assert built.errors == []
    (page,) = sheet(built, WAYS[way])
    assert len(slants(page)) == 2
    assert overlaps(page) == []
    assert page_faults(built) == []


@STYLES
@pytest.mark.parametrize("first", ["load(B[{n}])", "with wire(S[{n}].no): load(B[{n}])"])
def test_a_page_can_end_between_two_links(tmp_path: Path, way: str, first: str) -> None:
    pins = (
        'B = [ControlRelay(f"B{n}").pin(Return, N1).spare("contact") for n in range(30)]\n'
        'S = [LimitSwitch(f"S{n}") for n in range(30)]'
    )
    if "S[" not in first:
        pins = pins.splitlines()[0]
    rows = LOADS + "\n".join("    " + first.format(n=n) for n in range(30))
    built = build(tmp_path, rows, pins)
    assert built.errors == []
    pages = sheet(built, WAYS[way])
    assert len(pages) > 1
    assert sum(len(slants(page)) for page in pages) == 29
    for page in pages:
        assert slants(page)
        assert set(slants(page)).isdisjoint(dots(page))
        assert overlaps(page) == []
    assert page_faults(built) == []


@STYLES
def test_rows_without_a_chain_have_no_slant(tmp_path: Path, way: str) -> None:
    (page,) = sheet(build(tmp_path, STAR), WAYS[way])
    assert slants(page) == []
    assert dots(page)


@STYLES
@pytest.mark.parametrize(
    ("rows", "pins"),
    [
        (
            "    with wire(TB1[7]): load(R1)\n    with wire(TB1[7]): load(R2)\n    load(R3)",
            "",
        ),
        (
            "    sense(PLC2.x[1])\n    sense(PLC2.x[1])\n    load(R1)",
            CARD.replace('"X6"', '"X2", "X5", "X6"'),
        ),
    ],
    ids=["a terminal", "an input"],
)
def test_a_row_whose_first_pin_another_row_draws_keeps_the_dot(
    tmp_path: Path, rows: str, pins: str, way: str
) -> None:
    """No line runs to the pin a second time, so there is no link to slant."""
    built = build(tmp_path, LOADS + rows, pins)
    (page,) = sheet(built, WAYS[way])
    assert len(slants(page)) == 1
    assert dots(page)
    assert overlaps(page) == []
    assert page_faults(built) == []
