"""A sheet draws the pin that several outputs of a PLC card share once, such as V1, with its core and its terminal.

`DRAWINGS` holds rows and returns that leave PLC2 at a shared pin. The
outputs Y1 to Y4 of the card share V1, and Y5 and Y6 share V2. Each
drawing builds with no error. The tests of the page check take a part of
such a page away, or draw V1 a second time, and the check of
`ferrule.grid.nets` must report it. The last tests look at single pages,
also of drawings that the build rejects.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from itertools import count

import page_checks
import pytest
import test_shapes as shapes
from crossed import cross
from mixed_shapes import _block, drawing
from test_grid import _mutations_are_reported
from ways import STYLES, sized

import ferrule
from ferrule.built import BuiltProject, drawn_cords
from ferrule.grid.cells import SIDES, STEP, Cell, Grid, Port, Side
from ferrule.grid.compose import _Composer
from ferrule.grid.nets import Fault, check_pages
from ferrule.grid.page import package
from ferrule.grid.sheet import composed
from ferrule.ids import PinId
from ferrule.style import Style
from ferrule.wirelist import wire_list

V1, V2 = PinId("PLC2", "V1"), PinId("PLC2", "V2")
Y1, Y2, Y3, Y4, Y5, Y6 = (f"PLC2.y[{n}]" for n in range(1, 7))


def _rows(*headers: str, head: str = "power(P, ret=N1)") -> str:
    """Return a block with a row for each of *headers*, and a load in each row."""
    return _block(*(f"with wire({h}): load(R{n})" for n, h in enumerate(headers, 1)), head=head)


def _returns(*ways: str, blocks: bool = False) -> str:
    """Return a load for each of *ways*, what its return runs through to N1. With *blocks*, each load has its own block."""
    loads = [f"load(R{n})" for n in range(1, len(ways) + 1)]
    rows = "".join(map(_block, loads)) if blocks else _block(*loads)
    return rows + "".join(
        f"    R{n}.pin(Return, And({way}, N1))\n" for n, way in enumerate(ways, 1)
    )


def _to(load: int, *way: str) -> str:
    """Return the line that lets load R*load* return through each place of *way*."""
    return f"    R{load}.pin(Return, And({', '.join(way)}))\n"


TWO_BLOCKS = _returns(Y1, Y2, blocks=True)
S2 = 'with Sheet("S2"):\n'
DRAWINGS = {
    "three rows": _rows(Y1, Y2, Y3),
    "three returns": _returns(Y1, Y2, Y3),
    "returns in two blocks": TWO_BLOCKS,
    "two loads in each row": _block(
        f"with wire({Y1}):",
        "    load(R1)",
        "    load(R2)",
        f"with wire({Y2}):",
        "    load(R3)",
        "    load(R4)",
    ),
    "another row between": _rows(Y1, "LS1.no", Y2),
    "one terminal after the card": _rows(f"{Y1}, TB2[1]", f"{Y2}, TB2[1]"),
    "two terminals after the card": _rows(f"{Y1}, TB2[1]", f"{Y2}, TB2[2]", f"{Y3}, TB2[1]"),
    "two shared pins": _rows(Y3, Y5, Y4, Y6),
    "a switch before the lower row": _rows(Y1, f"LS1.no, {Y2}"),
    "a switch before the upper row": _rows(f"LS1.no, {Y1}", Y2),
    "switches around the lower row": _rows(f"{Y1}, LS1.no", f"LS2.no, {Y2}, LS3.no"),
    "a branch of an Or each": _rows(f"Or({Y1}, {Y2})", Y3),
    "a branch each, with a switch after": _rows(f"Or(And({Y1}, LS1.no), And({Y2}, LS2.no))"),
    "rows in two blocks": _rows(Y1, Y2) + _block(f"with wire({Y3}): load(R3)"),
    "a chain": _rows(Y1, Y2, Y3, head="power(P, ret=N1), chain()"),
    "a chain behind each output": _block(
        f"with wire({Y1}), chain():",
        "    load(R1)",
        "    load(R2)",
        f"with wire({Y2}), chain():",
        "    load(R3)",
        "    load(R4)",
    ),
    "returns with a switch after the card": _returns(f"{Y1}, LS1.no", f"{Y2}, LS2.no"),
    "returns with switches around the card": _returns(f"{Y1}, LS1.no", f"LS2.no, {Y2}, LS3.no"),
    "an Or under a row with two loads": _block(
        f"with wire({Y1}): load(R1)",
        "with wire(LS1.no, LS2.no):",
        "    load(R2)",
        "    load(R3)",
        f"with wire(Or({Y2}, {Y3})): load(R4)",
    ),
    "a return to the load of a row": _block(
        f"with wire({Y1}): load(R1)", "load(R2)", "with wire(LS1.no): load(R3)"
    )
    + f"    R2.pin(Return, And({Y2}, R1['A1']))\n",
    "returns with a terminal after one": _returns(f"{Y1}, TB2[1]", Y2, blocks=True),
}
# Returns to a load, in drawings where a row draws V1 but not the wire of the return.
TO_LOADS = {
    "a return to a load of another sheet": _rows(Y1)
    + S2
    + _block("load(R2)", f"with wire({Y3}): load(R3)")
    + _to(2, Y2, "R1['A1']"),
    "a return to the last load of another sheet": _block(f"with wire({Y1}): load(R3)")
    + S2
    + _block(f"with wire({Y3}): load(R1)", "load(R2)")
    + _to(2, Y2, "R3['A1']"),
    "returns to two loads of another sheet": _rows(Y1, Y4)
    + S2
    + _block("load(R3)", "load(R4)")
    + _to(3, Y2, "R1['A1']")
    + _to(4, Y3, "R2['A1']"),
    "a return past the terminal of a row": _block(f"with wire({Y1}, TB2[1]): load(R1)", "load(R3)")
    + _to(3, Y2, "R1['A1']"),
    "returns past the terminal of a row": _block(
        f"with wire({Y1}, TB2[1]):", "    load(R1)", "    load(R2)", "load(R3)", "load(R4)"
    )
    + _to(3, Y2, "R1['A1']")
    + _to(4, f"LS1.no, {Y3}", "R2['A1']"),
}
# Paper on which the rows of most of `DRAWINGS` take several pages.
SMALL = {
    name: sized(style, *((300, 430) if name == "iec" else (792, 250)))
    for name, style in STYLES.items()
}
CARDS = {"with a module": (), "with no module": ("PLC2",)}


def _built(rows: str, plain: Sequence[str] = ()) -> BuiltProject:
    built = ferrule.build(shapes._record(drawing(rows, plain)))
    assert [f.concise() for f in built.errors] == []
    return built


def _pages(built: BuiltProject, style: Style) -> list[Grid]:
    """Return the pages of the last sheet with rows, as ferrule draws them in *style*."""
    number = [sheet.number for sheet in built.sheets if sheet.blocks][-1]
    pages = [page for page in package(built, style).pages if page.number == number]
    return [page.placed.grid for page in pages if page.placed.grid.cells]


def _faults(pages: Sequence[Grid], built: BuiltProject) -> list[Fault]:
    return check_pages(pages, built, [sheet for sheet in built.sheets if sheet.blocks][-1])


@pytest.mark.parametrize(
    ("rows", "plain", "name"),
    cross(DRAWINGS | TO_LOADS, CARDS, {name: name for name in STYLES}),
)
def test_a_sheet_draws_a_shared_pin_once(rows: str, plain: Sequence[str], name: str) -> None:
    built = _built(rows, plain)
    cords = drawn_cords(built)
    whole = composed(built, [s for s in built.sheets if s.blocks][-1], STYLES[name])
    for pages in ([whole], _pages(built, STYLES[name]), _pages(built, SMALL[name])):
        assert _faults(pages, built) == []
        drawn = Counter(
            port.pin for page in pages for cell in page.cells.values() for port in cell.ports
        )
        for pin in {V1, V2} & drawn.keys():
            after = (
                [*(cord.pin for cord in cords[pin].cords), cords[pin].lands] if not plain else []
            )
            assert {each: drawn[each] for each in (pin, *after)} == dict.fromkeys((pin, *after), 1)
    for style in (STYLES[name], SMALL[name]):
        assert page_checks.package_faults(built, package(built, style), style) == []


@pytest.mark.parametrize("way", ["three rows", "three returns", "returns in two blocks"])
def test_the_wire_list_counts_the_wires_of_a_shared_pin_once(way: str) -> None:
    found = [(row.start, row.end) for row in wire_list(_built(DRAWINGS[way], ("PLC2",)))]
    loads = [("PLC2:V1", f"R{n}:A1") for n in (1, 2, 3)]
    wires = loads if way == "three rows" else [("N1", "PLC2:V1")]
    assert [ends for ends in found if "PLC2:V1" in ends] == wires


def _without(pages: Sequence[Grid], pin: PinId, bare: bool) -> list[Grid]:
    """Return *pages* without the line from *pin* up to the name at its end, and without *pin* unless *bare*.

    The contact of the pin keeps its other side.
    """
    out = list(pages)
    for k, page in enumerate(pages):
        cells = dict(page.cells)
        for at, cell in page.cells.items():
            if cell.e is None or cell.e.pin != pin:
                continue
            e = cell.e if bare else None
            cells[at] = replace(cell, e=e, east=None, sides=cell.sides.replace("E", ""))
            ways: list[tuple[tuple[int, int], Side]] = [(at, "E")] if "E" in cell.sides else []
            while ways:
                (track, column), side = ways.pop()
                step = STEP[side]
                to = track + step[0], column + step[1]
                if (gone := cells.pop(to, None)) is not None:
                    ways += [(to, each) for each in SIDES if each in gone.sides]
        out[k] = replace(page, cells=cells)
    return out


@pytest.mark.parametrize("name", ["us", "iec"])
@pytest.mark.parametrize("cut", [False, True], ids=["whole", "cut"])
@pytest.mark.parametrize("bare", [False, True], ids=["pin and name", "name"])
@pytest.mark.parametrize("way", ["returns in two blocks", "three returns"])
def test_the_check_reports_a_shared_pin_that_no_return_draws(
    way: str, bare: bool, cut: bool, name: str
) -> None:
    built = _built(DRAWINGS[way], ("PLC2",))
    pages = _pages(built, (SMALL if cut else STYLES)[name])
    assert (len(pages) > 1) is cut
    assert _faults(pages, built) == []
    lost = _without(pages, V1, bare)
    assert lost != pages
    found = {(fault.kind, fault.text) for fault in _faults(lost, built)}
    assert ("undrawn", "the name that PLC2:V1 returns to") in found


@pytest.mark.parametrize("plain", CARDS.values(), ids=CARDS)
def test_the_check_reports_the_lost_name_of_a_second_return(
    plain: Sequence[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second return ends at the card, as if the first one had drawn the wires of both."""
    built = _built(TO_LOADS["returns to two loads of another sheet"], plain)
    monkeypatch.setattr(_Composer, "_lacks", lambda self, pin: [])
    found = {(fault.kind, fault.text) for fault in _faults(_pages(built, STYLES["us"]), built)}
    assert ("undrawn", "the name of R2:A1") in found


@pytest.mark.parametrize("name", ["us", "iec"])
@pytest.mark.parametrize("way", ["returns in two blocks", "three returns", "three rows"])
def test_the_check_reports_a_shared_pin_that_stands_twice(way: str, name: str) -> None:
    built = _built(DRAWINGS[way], ("PLC2",))
    (page,) = _pages(built, STYLES[name])

    def again(cell: Cell) -> Cell:
        drawn = cell.w is not None and cell.w.pin == PinId("PLC2", "Y2")
        point = next(c.e.point for c in page.cells.values() if c.e is not None and c.e.pin == V1)
        return replace(cell, e=Port(V1, point)) if drawn else cell

    more = replace(page, cells={at: again(cell) for at, cell in page.cells.items()})
    assert ("twice", "PLC2:V1 drawn again") in {(f.kind, f.text) for f in _faults([more], built)}


@pytest.mark.parametrize("name", ["us", "iec"])
@pytest.mark.parametrize("plain", CARDS.values(), ids=CARDS)
@pytest.mark.parametrize("way", ["returns in two blocks", "three returns", "three rows"])
def test_the_check_reports_each_lost_cell_of_lines_that_share_a_pin(
    way: str, plain: Sequence[str], name: str
) -> None:
    _mutations_are_reported(_built(DRAWINGS[way], plain), STYLES[name])


def _boxes(page: Grid) -> list[list[tuple[str | None, str | None]]]:
    """Return the names of the pins on the two sides of each box of outputs of PLC2, from the top down."""
    found = sorted(
        (glyph.track, glyph.pins)
        for glyph in page.glyphs
        if glyph.device == "PLC2" and (glyph.pins[0][0] or "").startswith("Y")
    )
    return [list(pins) for _, pins in found]


def test_rows_that_follow_each_other_share_one_box() -> None:
    behind = _rows(*(f"LS{n}.no, PLC2.y[{n}]" for n in (1, 2, 3)))
    for rows in (DRAWINGS["three rows"], DRAWINGS["three returns"], behind):
        (page,) = _pages(_built(rows, ("PLC2",)), STYLES["us"])
        assert _boxes(page) == [[("Y1", "V1"), ("Y2", None), ("Y3", None)]]
    (page,) = _pages(_built(DRAWINGS["two shared pins"], ("PLC2",)), STYLES["us"])
    assert _boxes(page) == [[("Y3", "V1"), ("Y5", "V2"), ("Y4", None), ("Y6", None)]]


def test_a_second_box_of_the_card_has_no_shared_pin() -> None:
    (page,) = _pages(_built(DRAWINGS["another row between"], ("PLC2",)), STYLES["us"])
    assert _boxes(page) == [[("Y1", "V1")], [("Y2", None)]]


def test_a_page_that_ends_in_the_box_does_not_draw_the_shared_pin_again() -> None:
    built = _built(_rows(Y1, Y2, Y3, Y4), ("PLC2",))
    pages = _pages(built, sized(STYLES["us"], 792, 210))
    boxes = [_boxes(page) for page in pages]
    assert len([each for each in boxes if each]) > 1
    assert [pin for page in boxes for box in page for pin in box] == [
        ("Y1", "V1"),
        ("Y2", None),
        ("Y3", None),
        ("Y4", None),
    ]
    assert _faults(pages, built) == []


def test_a_line_with_no_way_from_the_shared_pin_starts_at_its_name() -> None:
    # Y2 stands right of V1 on the row under it, so a line from V1 to R2 would run through Y2.
    built = _built(DRAWINGS["a switch before the lower row"], ("PLC2",))
    (page,) = _pages(built, STYLES["us"])
    assert "PLC2 V1 / 1" in {glyph.text for glyph in page.glyphs}


def test_a_return_ends_at_the_card_when_a_row_draws_the_shared_pin() -> None:
    # The build rejects this drawing, because V1 would join R1:A1 and N1. No line may run
    # from V1 in the row through the load R2 to the return.
    rows = _block(f"with wire({Y1}): load(R1)", "load(R2)")
    text = drawing(rows + f"    R2.pin(Return, And({Y2}, N1))\n", ("PLC2",))
    built = ferrule.build(shapes._record(text))
    assert [f.code for f in built.errors] == ["pin-two-points"]
    (page,) = _pages(built, STYLES["us"])
    assert page.problems == ()
    assert _faults([page], built) == []
    assert _boxes(page) == [[("Y1", "V1")], [("Y2", None)]]


def test_a_return_draws_no_stub_at_a_shared_pin_that_is_on_no_point() -> None:
    # The build rejects this drawing, because V1 would join N1 and TB2:2. So V1 is on no point.
    text = _block("load(R1)", "load(R2)") + _to(1, Y1, "N1") + _to(2, Y2, "TB2[2]")
    built = ferrule.build(shapes._record(drawing(text, ("PLC2",))))
    assert "pin-two-points" in [f.code for f in built.errors]
    (page,) = _pages(built, STYLES["us"])
    assert {fault.kind for fault in _faults([page], built)} & {"loose", "false"} == set()


def test_an_output_that_two_rows_name_draws_the_shared_pin_once() -> None:
    # The build rejects this drawing, because a part can be in one row only.
    built = ferrule.build(shapes._record(drawing(_rows(Y1, Y2, Y1), ("PLC2",))))
    assert "contact-twice" in [f.code for f in built.errors]
    (page,) = _pages(built, STYLES["us"])
    assert _boxes(page) == [[("Y1", "V1"), ("Y2", None)], [("Y1", None)]]


# A block device that is no card. Its outputs are dry contacts, so an `Or` can join them. A1 to A4
# share the pin C.
DRY = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Through


class Outputs(Device):
    drawn_as = "block"

    def define(self):
        return {f"a{n}": Through(f"A{n}", "C") for n in range(1, 5)}


P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
with Location("Main"):
    TB2 = Strip("TB2", M=Terminals([1, 2, 3], wires=9))
"""


def _dry(rows: str) -> BuiltProject:
    """Return the build of *rows*, in which each `{y}` is the next output of U1 and each `{l}` a new limit switch."""
    outputs, switches = count(1), count(1)
    rows = re.sub(r"\{y\}", lambda _: f"U1.a{next(outputs)}", rows)
    rows = re.sub(r"\{l\}", lambda _: f"LS{next(switches)}.no", rows)
    text = DRY + "".join(
        f'    {tag} = ControlRelay("{tag}").spare("contact")\n'
        for tag in sorted(set(re.findall(r"\bR\d\b", rows)))
    )
    text += "".join(f'    LS{n} = LimitSwitch("LS{n}")\n' for n in range(1, next(switches)))
    spares = ", ".join(f'"A{n}"' for n in range(1, 5) if f"U1.a{n}" not in rows)
    text += '    U1 = Outputs("U1")' + (f".spare({spares})\n" if spares else "\n")
    built = ferrule.build(shapes._record(text + 'with Sheet("S"):\n' + rows))
    assert [f.concise() for f in built.errors] == []
    return built


def _named(*values: str) -> dict[str, str]:
    return {value: value for value in values}


def _assert_no_faults(built: BuiltProject, name: str) -> None:
    """Assert that the last sheet of *built* has no fault and draws the pin C once, whole and on small pages."""
    whole = composed(built, [s for s in built.sheets if s.blocks][-1], STYLES[name])
    for pages in ([whole], _pages(built, SMALL[name])):
        assert _faults(pages, built) == []
        ports = [port for page in pages for cell in page.cells.values() for port in cell.ports]
        assert sum(port.pin == PinId("U1", "C") for port in ports) == 1


WAYS_IN = _named(
    "{y}",
    "{l}, {y}",
    "Or({y}, {l})",
    "Or({l}, {y})",
    "Or(And({l}, {y}), {l})",
    "Or({l}, And({l}, {y}))",
    "Or({y}, {l}), {l}",
    "{l}, Or({l}, {y})",
    "{y}, TB2[1]",
)
LAST = {
    "no more": ("", ""),
    "a third row": ("", "        with wire({y}): load(R3)\n"),
    "a block under them": ("", '    with power(U1["C"], ret=N1): load(R3)\n'),
    "a block over them": ('    with power(U1["C"], ret=N1): load(R3)\n', ""),
}


@pytest.mark.parametrize("name", STYLES)
@pytest.mark.parametrize("around", list(LAST.values())[1:3], ids=list(LAST)[1:3])
def test_an_or_that_joins_left_of_the_line_of_the_shared_pin_has_no_fault(
    around: tuple[str, str], name: str
) -> None:
    # C stands right of the switch LS1, and the line to the last row runs down beside it. The line
    # of the second `Or` joins further left, so it can't turn on that line.
    rows = _block(
        "with wire(Or(And({l}, {y}), {l})): load(R1)", "with wire(Or({y}, {l})): load(R2)"
    )
    _assert_no_faults(_dry(around[0] + rows + around[1]), name)


@pytest.mark.parametrize(
    ("first", "second", "around", "name"), cross(WAYS_IN, WAYS_IN, LAST, _named(*STYLES))
)
def test_rows_through_one_shared_pin_have_no_fault(
    first: str, second: str, around: tuple[str, str], name: str
) -> None:
    rows = _block(f"with wire({first}): load(R1)", f"with wire({second}): load(R2)")
    _assert_no_faults(_dry(around[0] + rows + around[1]), name)


# The row of the load that the returns go to, the row of the sheet that draws C, and the returns.
TO = _named("{y}", "{y}, TB2[1]", "{l}, {y}", "Or({l}, {y})")
BESIDE = {
    "no row": "load(R2); load(R3)",
    "a row over them": "with wire({y}): load(R1); load(R2); load(R3)",
    "a row between them": "load(R2); with wire({y}): load(R1); load(R3)",
    "a row with a terminal under them": "load(R2); load(R3); with wire({y}, TB2[2]): load(R1)",
}
BACK = {
    "one return": ("{y}",),
    "two returns": ("{y}", "{y}"),
    "switches before C": ("{l}, {y}", "{y}"),
    "a terminal after C": ("{y}, TB2[3]",),
}


@pytest.mark.parametrize(
    ("to", "beside", "back", "apart", "name"),
    cross(TO, BESIDE, BACK, {"one sheet": False, "two sheets": True}, _named(*STYLES)),
)
def test_returns_through_one_shared_pin_have_no_fault(
    to: str, beside: str, back: tuple[str, ...], apart: bool, name: str
) -> None:
    rows = _block(f"with wire({to}): load(R4)") + S2 * apart + _block(*beside.split("; "))
    rows += "".join(_to(n, way, "R4['A1']") for n, way in enumerate(back, 2))
    _assert_no_faults(_dry(rows), name)
