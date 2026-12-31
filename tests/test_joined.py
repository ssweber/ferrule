"""Tests for rows that end at one place, which the page joins there (`ferrule.grid.joined`)."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from itertools import permutations
from operator import le

import pytest
import test_comments as comments
import test_shapes as shapes
from crossed import cross
from joined_rows import (
    APART,
    CORES,
    ENDS,
    FROM,
    JOIN,
    JOINED_ROWS,
    ON,
    PARTED_ROWS,
    TURNED,
    drawing,
)
from once import undrawn
from ways import WAYS

import ferrule
from ferrule.built import BuiltProject, BuiltSheet
from ferrule.grid import joined
from ferrule.grid.cells import Grid
from ferrule.grid.cut import _breaks
from ferrule.grid.joined import rows_joined
from ferrule.grid.nets import check
from ferrule.grid.page import Package, package
from ferrule.grid.sheet import composed
from ferrule.ids import PinId
from ferrule.style import PRESETS, Style

US = PRESETS["us"]

# The three ways to write a reversing pair, with the pins of CB1 that feed M2 from line 1 down, and
# the terminals or the pins of the motor that its lines join.
SPELLINGS = {
    "a pair that ends at terminals, turned at the terminals": ("2 4 6", "TB:3 TB:2 TB:1"),
    "a pair that ends at the motor, turned at the source": ("6 4 2", "MTR1:T1 MTR1:T2 MTR1:T3"),
    "a pair with the terminals in each row": ("6 4 2", "TB:1 TB:2 TB:3"),
}


def built_of(text: str) -> BuiltProject:
    built = ferrule.build(shapes._record(text))
    assert [f.concise() for f in built.errors] == []
    return built


def whole(built: BuiltProject, style: Style = US, apart: bool = False) -> Grid:
    """Return the grid of the one ladder sheet of *built*."""
    (sheet,) = (each for each in built.sheets if each.blocks)
    return composed(built, sheet, style, apart=apart)


def number(built: BuiltProject) -> int:
    return next(sheet.number for sheet in built.sheets if sheet.blocks)


def places(grid: Grid) -> Counter[str]:
    """Return how many cells of *grid* draw each first pin of a motor, an overload or a terminal."""
    pins = (cell.w.pin for cell in grid.cells.values() if cell.w is not None)
    return Counter(str(pin) for pin in pins if str(pin).startswith(("MTR", "OL", "TB")))


def grids(found: Package) -> list[Grid]:
    return [page.placed.grid for page in found.pages if page.placed.grid.cells]


@pytest.mark.parametrize(("text", "style"), cross(JOINED_ROWS | PARTED_ROWS, WAYS))
def test_the_rows_draw_as_a_package_that_checks_clean(text: str, style: Style) -> None:
    shapes.check_grid(text, style)
    found = package(built_of(text), style).findings
    assert [f for f in found if f.code in ("page-mismatch", "wire-not-drawn")] == []


@pytest.mark.parametrize("name", JOIN)
def test_the_page_draws_the_place_where_rows_end_once(name: str) -> None:
    built = built_of(JOINED_ROWS[name])
    found = whole(built)
    assert set(places(found).values()) == {1}
    # With its rows apart, the sheet draws the motor or a terminal once for each row.
    assert max(places(whole(built, apart=True)).values()) > 1


@pytest.mark.parametrize("name", SPELLINGS)
def test_a_pair_swaps_two_lines_on_the_side_where_its_rows_do(name: str) -> None:
    built = built_of(JOINED_ROWS[name])
    fed, onto = (each.split() for each in SPELLINGS[name])
    found = whole(built)
    wires = {wire.id: wire for wire in built.wires}
    tracks = {
        (port.pin, side): (at, port)
        for at, cell in found.cells.items()
        for port, side in ((cell.w, "W"), (cell.e, "E"))
        if port is not None and port.pin is not None
    }
    for line, (inside, outside) in enumerate((("1L1", "2T1"), ("3L2", "4T2"), ("5L3", "6T3"))):
        (top, into) = tracks[PinId("M2", "1L1"), "W"][0], tracks[PinId("M2", inside), "W"]
        # The lines of M2 stand in the order of its poles.
        assert into[0] == (top[0] + line, top[1])
        assert into[1].wire is not None
        assert str(wires[into[1].wire].start) == f"CB1:{fed[line]}"
        # The build draws a wire from each pole of M2 to the place where its line joins.
        out = {str((w.drawn or (w.start, w.end))[1]) for w in wires.values() if _starts(w, outside)}
        assert out == {onto[line]}
    # The lanes nest, so no line crosses another beside M2.
    beside = {top[0] + line for line in range(3)}
    crossed = [at for at, cell in found.cells.items() if cell.token == "crossing"]
    assert [at for at in crossed if at[0] in beside] == []


def _starts(wire: ferrule.built.BuiltWire, pin: str) -> bool:
    """Say whether *wire* leaves *pin* of M2, as the rows draw it."""
    return (wire.drawn or (wire.start, wire.end))[0] == PinId("M2", pin)


@pytest.mark.parametrize("name", APART)
def test_other_rows_stay_apart(name: str) -> None:
    built = built_of(JOINED_ROWS[name])
    assert rows_joined(built, number(built)) is built
    joined, apart = whole(built), whole(built, apart=True)
    assert (joined.cells, joined.glyphs) == (apart.cells, apart.glyphs)


def test_rows_on_two_sheets_stay_apart() -> None:
    text = drawing(
        f"{FROM} as (A, B, C):\n    with wire(M1): load(MTR1)\n"
        "with power(C, B, A), wire(M2): load(MTR1)\n"
    )
    head, last = text.rsplit("    with power(", 1)
    built = built_of(f'{head}with Sheet("Other"):\n    with power({last}')
    sheets = [sheet for sheet in built.sheets if sheet.blocks]
    assert len(sheets) == 2
    for sheet in sheets:
        assert rows_joined(built, sheet.number) is built
        assert check(composed(built, sheet, US), built, sheet) == []


@pytest.mark.parametrize(
    ("name", "way"),
    [
        ("a pair with a header too long for a page", "iec"),
        ("a pair with a header too long for a page", "us-upright"),
        ("nine contactors at one motor", "us"),
        ("nine contactors at one motor", "iec-level"),
    ],
)
def test_a_sheet_that_a_cut_would_part_keeps_its_rows_apart(name: str, way: str) -> None:
    built = built_of(PARTED_ROWS[name])
    found = package(built, WAYS[way])
    assert rows_joined(built, number(built)) is not built
    assert all(grid.apart for grid in grids(found))
    assert [f for f in found.findings if f.level == "error"] == []


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize(
    ("name", "motors"),
    [
        ("a pair with the terminals in each row", 1),
        ("a pair with the terminals and the cores of a cable in each row", 1),
        # The third row names no terminal, so it draws the motor too.
        ("a third row that joins after the terminals of a pair", 2),
        # No row names a terminal before the motor.
        ("a pair that ends at the motor, turned at the source", 2),
    ],
)
def test_a_later_row_that_stands_apart_ends_at_the_terminals(
    name: str, motors: int, way: str
) -> None:
    built = built_of(JOINED_ROWS[name])
    (sheet,) = (each for each in built.sheets if each.blocks)
    found = whole(built, WAYS[way], apart=True)
    count = places(found)
    assert count["MTR1:T1"] == motors
    assert count["TB:1"] == (0 if "ends at the motor" in name else 2)
    assert check(found, built, sheet) == []
    assert undrawn([found], built, sheet) == []


FAR = "(TB[4], TB[5], TB[6])"
SHARED = {
    "a row with no terminals": ([ENDS, "", ENDS], (2, 2, 0)),
    "a row with no terminals, and three with them": ([ENDS, ENDS, "", ENDS], (2, 3, 0)),
    "a row with no cable": ([f"{ENDS}, {CORES}", "", f"{ENDS}, {CORES}"], (2, 2, 0)),
    "a row that joins at the second terminals": (
        [f"{ENDS}, {FAR}", FAR, f"{ENDS}, {FAR}"],
        (1, 2, 2),
    ),
    "three ways to the motor": ([f"{ENDS}, {CORES}", CORES, f"{FAR}, {CORES}", ""], (2, 1, 1)),
}
"""What each row names after its contactor, and how often a sheet with its rows apart draws MTR1, TB:1 and TB:4."""


def sharing(rows: Sequence[str]) -> str:
    """Return the drawing of a motor with a contactor in each row. Each of *rows* follows its contactor."""
    heads = [f"M{n}, {row}".removesuffix(", ") for n, row in enumerate(rows, start=1)]
    return drawing(f"{FROM}:\n" + "".join(f"    with wire({each}): load(MTR1)\n" for each in heads))


@pytest.mark.parametrize("apart", [False, True], ids=["joined", "apart"])
@pytest.mark.parametrize("way", ["us", "iec"])
@pytest.mark.parametrize("name", SHARED)
def test_every_order_of_the_rows_draws_each_wire_once(name: str, way: str, apart: bool) -> None:
    """Each comment prints too. Rows that join draw a place no more often than rows that stand apart."""
    rows, counts = SHARED[name]
    for order in permutations(rows):
        built = comments.commented(built_of(sharing(order)), comments.TEXTS["short"])
        (sheet,) = (each for each in built.sheets if each.blocks)
        found = whole(built, WAYS[way], apart=apart)
        count = places(found)
        drawn = (count["MTR1:T1"], count["TB:1"], count["TB:4"])
        assert drawn == counts if apart else all(map(le, drawn, counts)), order
        assert check(found, built, sheet) == [], order
        assert undrawn([found], built, sheet) == [], order
        said = {text for cell in found.cells.values() for text in cell.comments}
        assert said == comments.items(built).keys(), order


@pytest.mark.parametrize("way", WAYS)
def test_the_check_reports_a_joined_row_that_leaves_one_terminal_by_two_branches(
    way: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no row cut at the terminals, the page draws the wire from TB:1 to the motor twice."""
    monkeypatch.setattr(joined._Sheet, "shares", lambda *_: 0)
    built = built_of(sharing([ENDS, "", ENDS]))
    (sheet,) = (each for each in built.sheets if each.blocks)
    faults = check(whole(built, WAYS[way]), built, sheet)
    assert {(f.kind, f.text) for f in faults} == {
        ("repeated", f"the line that leaves TB:{n}") for n in (1, 2, 3)
    }


NEXT = f"with power(A, B, C), wire(M3): feed({FAR})\n"
NAMES = {
    "after the terminals": (f"with wire(M2, {ENDS}) as (A, B, C): load(MTR1)", "TB:1"),
    "before the terminals": (f"with wire(M2) as (A, B, C): feed({ENDS})", "M2:2T1"),
    "before a header": (f"with wire(M2) as (A, B, C), wire({ENDS}): load(MTR1)", "M2:2T1"),
}
"""A second row to the motor whose names the next sheet starts at, and the pin that A stands for."""


def named(row: str) -> tuple[BuiltProject, BuiltSheet]:
    """Return the build of two rows to one motor, where *row* is the second, and the sheet of the two."""
    text = drawing(f"{FROM}:\n    with wire(M1, {ENDS}): load(MTR1)\n    {row}\n{NEXT}")
    built = built_of(text.replace(f"    {NEXT}", f'with Sheet("On"):\n    {NEXT}'))
    return built, next(sheet for sheet in built.sheets if sheet.blocks)


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", NAMES)
def test_a_name_stands_where_the_wire_of_the_next_sheet_leaves(name: str, way: str) -> None:
    row, pin = NAMES[name]
    built, sheet = named(row)
    assert f"{pin}>M3:1L1" in {str(wire.id) for wire in built.wires}
    found = composed(built, sheet, WAYS[way])
    assert [str(at) for g in found.glyphs if g.text == "A" for at in g.cites] == [pin]
    # A row that goes on after the terminals is not cut there, so it draws the motor again.
    again = {("repeated", f"TB:{n}>MTR1:T{n} into MTR1:T{n}") for n in (1, 2, 3)}
    faults = {(f.kind, f.text) for f in check(found, built, sheet)}
    assert faults == (again if pin == "TB:1" else set())


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize(
    "use",
    [
        f"with power(A, B, C), wire(M3): feed({FAR})",
        f"with power(A, B, C):\n    with wire(M3): feed({FAR})",
        "with power(P, ret=B): load(R1)",
    ],
    ids=["a block", "a header", "a return"],
)
def test_a_row_stays_whole_when_its_own_sheet_uses_its_names(use: str, way: str) -> None:
    """The wire leaves after the terminals, and no check sees a name that stands before them."""
    row = NAMES["after the terminals"][0]
    text = drawing(f"{FROM}:\n    with wire(M1, {ENDS}): load(MTR1)\n    {row}\n{use}\n")
    built = built_of(text.replace(".pin(Return, N)", ""))
    (sheet,) = (each for each in built.sheets if each.blocks)
    faults = {(f.kind, f.text) for f in check(composed(built, sheet, WAYS[way]), built, sheet)}
    assert {("repeated", f"TB:{n}>MTR1:T{n} into MTR1:T{n}") for n in (1, 2, 3)} <= faults


@pytest.mark.parametrize("way", WAYS)
def test_the_check_reports_a_name_on_the_wrong_side_of_the_terminals(
    way: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With each row cut, the page takes A off the line before TB:1, and the wire leaves after it."""
    monkeypatch.setattr(joined._Sheet, "used", frozenset())
    built, sheet = named(NAMES["after the terminals"][0])
    faults = check(composed(built, sheet, WAYS[way]), built, sheet)
    assert {(f.kind, f.text) for f in faults} == {
        ("undrawn", f"the arrow of TB:{n}") for n in (1, 2, 3)
    }


@pytest.mark.parametrize("way", ["iec", "us-upright"])
@pytest.mark.parametrize(
    ("text", "motors", "terminals"),
    [
        # The drawing of issue #562.
        (JOINED_ROWS["a third row that joins after the terminals of a pair"], 2, 2),
        # The terminals of the last row stand in a row of their own.
        (
            drawing(
                f"{FROM} as (A, B, C):\n"
                f"    with wire(M1, X1, X2, X3, X4, X5, X6, X7, X8, {ENDS}): load(MTR1)\n"
                f"with power(C, B, A), wire(M2, {ENDS}): load(MTR1)\n"
                f"with power(A, B, C), wire(M3):\n    with wire({ENDS}): load(MTR1)\n"
            ),
            1,
            3,
        ),
    ],
    ids=["a third row with no terminals", "terminals in each row"],
)
def test_the_later_rows_of_a_sheet_that_a_cut_would_part_end_at_the_terminals(
    text: str, motors: int, terminals: int, way: str
) -> None:
    # Twice the text of three lines makes each sheet too long for its joined rows.
    long = f"{comments.THREE_LINES} {comments.THREE_LINES}"
    built = comments.commented(built_of(text), lambda n: f"{n} {long}")
    pages = package(built, WAYS[way])
    assert all(grid.apart for grid in grids(pages))
    count = sum((places(grid) for grid in grids(pages)), Counter())
    assert (count["MTR1:T1"], count["TB:1"]) == (motors, terminals)
    assert comments.page_faults(built, pages) == []
    assert [f for f in pages.findings if f.code == "comment-not-drawn"] == []


def test_a_pair_that_fits_a_page_after_other_rows_joins_on_the_next_page() -> None:
    fill = "".join(
        f"with power(L1, L2, L3), wire(X{n}): feed((TB[4], TB[5], TB[6]))\nwith power(P): feed(TB[1])\n"
        for n in range(1, 6)
    )
    pair = JOIN["a pair that ends at the motor, turned at the source"]
    built = built_of(drawing(fill + pair))
    found = grids(package(built, US))
    assert len(found) > 1
    assert not any(grid.apart for grid in found)
    assert [n for grid in found if (n := places(grid)["MTR1:T1"])] == [1]


SAID = {"one line": "{}", "several lines": "{}\nwhile the guard is closed\nand the key is on"}
COMMENTED = {
    # Each comment stands by the symbol whose first pin has the same track.
    "a pair that goes on from the terminals": (
        f"{FROM}:\n    comment(A)\n    with wire(M1): feed({ENDS})\n"
        f"    comment(B)\n    with wire(M2): feed({TURNED})\ncomment(C)\n{ON}",
        {"M1:1L1": "AC", "M2:1L1": "B"},
    ),
    "only the second row": (
        f"{FROM}:\n    with wire(M1): feed({ENDS})\n    comment(A)\n"
        f"    with wire(M2): feed({TURNED})\n{ON}",
        {"M1:1L1": "", "M2:1L1": "A"},
    ),
    "the block, the row and the load of each": (
        f"{FROM} as (X, Y, Z):\n    comment(A)\n    with power(X, Y, Z):\n"
        "        comment(B)\n        with wire(M1):\n            comment(C)\n            load(MTR1)\n"
        "comment(D)\nwith power(Z, Y, X):\n    comment(E)\n    with wire(M2):\n"
        "        comment(F)\n        load(MTR1)\n",
        {"M1:1L1": "ABC", "M2:1L1": "DEF"},
    ),
    "three rows": (
        f"{FROM}:\n    comment(A)\n    with wire(M1): feed({ENDS})\n"
        f"    comment(B)\n    with wire(M2): feed({TURNED})\n"
        f"    comment(C)\n    with wire(M3): feed({ENDS})\ncomment(D)\n{ON}",
        {"M1:1L1": "AD", "M2:1L1": "B", "M3:1L1": "C"},
    ),
    "a third row that joins after the terminals of a pair": (
        f"{FROM}:\n    comment(A)\n    with wire(M1, {ENDS}): load(MTR1)\n"
        f"    comment(B)\n    with wire(M2, {ENDS}):\n        comment(C)\n        load(MTR1)\n"
        "    comment(D)\n    with wire(M3): load(MTR1)\n",
        {"M1:1L1": "A", "M2:1L1": "BC", "M3:1L1": "D"},
    ),
    "a third row after a block that goes on from a pair": (
        f"{FROM}:\n    comment(A)\n    with wire(M1): feed({ENDS})\n"
        f"    comment(B)\n    with wire(M2): feed({TURNED})\n    comment(C)\n"
        "    with power(TB[1], TB[2], TB[3]):\n        comment(D)\n        load(MTR1)\n"
        f"    comment(E)\n    with wire(M3, {ENDS}): load(MTR1)\n",
        {"M1:1L1": "ACD", "M2:1L1": "B", "M3:1L1": "E"},
    ),
}


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("words", SAID)
@pytest.mark.parametrize("name", COMMENTED)
def test_the_comment_of_a_joined_row_stands_by_its_own_contactor(
    name: str, words: str, way: str
) -> None:
    rows, by = COMMENTED[name]
    text = re.sub(r"comment\((\w)\)", lambda m: f"comment({SAID[words].format(m[1])!r})", rows)
    built = built_of(drawing(text))
    pages = package(built, WAYS[way])
    assert comments.faults(built, pages, WAYS[way]) == []
    assert [f for f in pages.findings if f.code == "comment-not-drawn"] == []
    (page,) = (page for page in pages.pages if page.placed.grid.cells)
    said = comments.printed(page)
    for pin, letters in by.items():
        (track,) = {
            track
            for (track, _), cell in page.placed.grid.cells.items()
            for port in cell.ports
            if str(port.pin) == pin
        }
        # The texts stand in the order of the file.
        here = sorted((each for each in said if each.track == track), key=lambda e: e.box().y)
        assert "".join(each.text[0] for each in here) == letters
    assert len(said) == sum(map(len, by.values()))


@pytest.mark.parametrize(("text", "way"), cross(JOINED_ROWS | PARTED_ROWS, {n: n for n in WAYS}))
def test_a_comment_on_each_row_that_ends_at_one_place(text: str, way: str) -> None:
    built = comments.commented(built_of(text), comments.TEXTS["three lines"])
    pages = package(built, WAYS[way])
    assert comments.faults(built, pages, WAYS[way]) == []
    assert comments.page_faults(built, pages) == []


def test_no_page_ends_between_joined_rows_with_comments() -> None:
    text = JOINED_ROWS["three contactors, the second turned"]
    bare = built_of(text)
    built = comments.commented(bare, comments.TEXTS["short"])
    assert {each.kind for each in whole(built).ranges} >= {"branch"}
    assert _breaks(whole(built)) == _breaks(whole(bare))


def test_the_motor_names_the_wire_that_ends_at_it() -> None:
    # The build joins the contactors in the order of their names. So the wire to the motor
    # leaves M1, though the row of M2 comes first, and a jumper joins M2 to M1.
    built = built_of(JOINED_ROWS["a pair whose second contactor has the first name"])
    wires = {wire.id: wire for wire in built.wires}
    pins = {PinId("MTR1", pin) for pin in ("T1", "T2", "T3")}
    ports = [
        port for cell in whole(built).cells.values() for port in cell.ports if port.pin in pins
    ]
    assert len(ports) == 3
    for port in ports:
        assert port.wire is not None
        assert port.wires == (port.wire,)
        assert wires[port.wire].end == port.pin
        assert str(wires[port.wire].start).startswith("M1:")


def test_a_pair_in_a_block_that_turns_the_lines_joins_no_row_after_the_block() -> None:
    # The first row of the page would cross its lines on the tracks of the lines themselves.
    text = drawing(
        f"{FROM} as (A, B, C):\n    with power(C, B, A):\n        with wire(M2): load(MTR1)\n"
        "        with wire(M3): load(MTR1)\n    with wire(M1): load(MTR1)\n"
    )
    assert places(whole(built_of(text)))["MTR1:T1"] == 2
    shapes.check_grid(text)


PAIR = f"{FROM}:\n    with wire(M1): feed({ENDS})\n    with wire(M2): feed({TURNED})\n"


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param(PAIR + "with power(TB[3], TB[2], TB[1]): load(MTR1)\n", id="another order"),
        pytest.param(f"with power(TB[1, 2, 3]): load(MTR1)\n{PAIR}", id="above the pair"),
    ],
)
def test_another_block_from_the_terminals_stays_apart(rows: str) -> None:
    built = built_of(drawing(rows))
    (sheet,) = (each for each in rows_joined(built, number(built)).sheets if each.blocks)
    assert len(sheet.blocks) == 2
    assert check(whole(built), built, sheet) == []
