"""A page draws the wire to each later row of a `chain()` with a slant, and no dot.

The wire leaves the line of the row before, right before the first symbol of the rows, for each
kind of row. test_chain.py tests the wires.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import pytest
from page_checks import line_faults
from test_chain import CHAINED, STAR, drawing, page_faults
from test_strips import build_any
from ways import WAYS

from ferrule.built import BuiltProject
from ferrule.grid.draw import cell as drawn
from ferrule.grid.layers import AtLead
from ferrule.grid.overlaps import overlaps
from ferrule.grid.page import draw, package
from ferrule.grid.placed import Placed
from ferrule.scene import Circle, Group, Item, Line
from ferrule.style import Style

STYLES = pytest.mark.parametrize("way", WAYS)
LOADS = "with power(P), wire(LS1.no), chain():\n"
MAINS = (
    'L1, L2, L3, PE = *Rail.supply("L1", "L2", "L3", volts="480vac"), Rail.earth("PE")\n'
    'C1 = Contactor("C1").spare("coil")\n'
)
MOTORS = MAINS + 'M1, M2, M3 = (Motor(f"M{n}").pin(Earth, PE) for n in (1, 2, 3))'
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
    "motors with a description": Kind(
        "with power(L1, L2, L3), wire(C1), chain():\n    load(M4)\n    load(M5)",
        3,
        MAINS + 'M4 = Motor("M4", "Infeed belt").pin(Earth, PE)\n'
        'M5 = Motor("M5", "Outfeed belt").pin(Earth, PE)',
    ),
    "switches with a spring": Kind(
        "with power(P), chain():\n    with wire(SS1.jog): load(R1)\n"
        "    with wire(SS2.jog): load(R2)",
        1,
        "SS1, SS2 = (Selector(\n"
        '    f"SS{n}", "Jog", positions="OFF JOG", contacts="JOG", spring="JOG"\n'
        ") for n in (1, 2))",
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


def joins(page: Placed, track: int, column: int) -> None:
    """Assert that the slant of a cell runs from the lane of the link to the line of the row."""
    _, (turn, end) = page.arms(track, column)[-1]
    lane, row = page.columns[column].mid, page.tracks[track]
    assert page.flow.along(*turn) == pytest.approx(lane)
    assert row.at < page.flow.across(*turn) < row.end
    assert page.flow.across(*end) == pytest.approx(row.at)
    assert lane < page.flow.along(*end) <= lane + page.style.grid + 1e-6
    # The line of the row goes on from the lane, to the slant's end or past it.
    after = page.grid.cells[track, column + 1]
    if after.glyph is not None:
        pin = page.glyphs[after.glyph].pin("in", after.line or 0)
        assert pin is not None
        lead = page.glyphs[after.glyph].lead(after.line or 0)
        assert page.flow.along(*end) <= page.flow.along(pin.x, pin.y) + lead + 1e-6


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
    assert line_faults(page) == []
    for at in slants(page):
        bent = [
            s for s in drawn(page, *at) if isinstance(s, Line) and s.x1 != s.x2 and s.y1 != s.y2
        ]
        assert len(bent) == 1, at
        joins(page, *at)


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
        _, (_, end) = page.arms(track, column)[-1]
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


TWO_CHAINS = (
    "with power(L1, L2, L3), chain():\n    with wire(C1): load(M1)\n    with wire(C2): load(M2)\n"
    "with power(P), chain():\n"
    + "\n".join(f"    with wire(S[{n}].no): load(B[{n}])" for n in range(30)),
    MAINS + 'C2 = Contactor("C2").spare("coil")\n'
    'M1, M2 = (Motor(f"M{n}").pin(Earth, PE) for n in (1, 2))\n'
    'B = [ControlRelay(f"B{n}").pin(Return, N1).spare("contact") for n in range(30)]\n'
    'S = [LimitSwitch(f"S{n}") for n in range(30)]',
)
TWELVE_MOTORS = (
    "with power(L1, L2, L3), wire(C1), chain():\n"
    + "\n".join(f"    load(W[{n}])" for n in range(12)),
    MAINS + 'W = [Motor(f"W{n}").pin(Earth, PE) for n in range(12)]',
)


@STYLES
@pytest.mark.parametrize(
    ("rows", "pins"), [TWO_CHAINS, TWELVE_MOTORS], ids=["two chains", "twelve motors"]
)
def test_a_page_cut_keeps_the_lanes_of_three_lines_apart(
    tmp_path: Path, rows: str, pins: str, way: str
) -> None:
    """The arrow of the cut stands in a lane of the links, and a lane is no column of symbols."""
    built = build(tmp_path, rows, pins)
    assert built.errors == []
    pages = sheet(built, WAYS[way])
    assert len(pages) > 1
    for page in pages:
        assert line_faults(page) == []
        assert overlaps(page) == []
        for at in slants(page):
            joins(page, *at)
    assert [f for f in package(built, WAYS[way]).findings if f.code.startswith("page")] == []
    assert page_faults(built) == []


@STYLES
def test_each_chain_of_a_block_stands_where_its_own_rows_do(tmp_path: Path, way: str) -> None:
    rows = LOADS.replace(", chain()", "") + (
        "    with chain():\n        load(R1)\n        load(R2)\n"
        "    with chain():\n        with wire(LS2.no): load(R4)\n        load(R5)"
    )
    built = build(tmp_path, rows)
    (page,) = sheet(built, WAYS[way])
    first, second = sorted(slants(page))
    glyph = page.grid.cells[first[0], first[1] + 1].glyph
    assert glyph is not None and page.grid.glyphs[glyph].text == "R1"
    assert second[1] < first[1]
    assert line_faults(page) == []
    assert page_faults(built) == []


def test_the_group_of_a_link_holds_no_line_of_its_row(tmp_path: Path) -> None:
    """The long run to R2 is the wire from the rail, and not the link to R3."""
    rows = (
        "with power(P), chain():\n    load(R1)\nwith power(P), chain():\n    load(R2)\n    load(R3)"
    )
    built = build(tmp_path, rows)
    (page,) = [p for p in package(built, WAYS["us"]).pages if p.label == "2"]
    found: dict[str, float] = {}

    def walk(items: Iterable[Item], wire: str) -> None:
        for item in items:
            if isinstance(item, Group):
                walk(item.items, dict(item.data).get("wire", wire))
            elif isinstance(item, Line) and item.role == "line":
                long = abs(item.x2 - item.x1) + abs(item.y2 - item.y1)
                found[wire] = found.get(wire, 0.0) + long

    walk(draw(built, page).items, "")
    assert found["P>R2:A1"] > page.placed.width / 2 > 2 * found["R2:A1>R3:A1"]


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
