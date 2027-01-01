"""Check drawings where a `ret=` takes the `as` name of a row of its sheet, and blocks start there too (#197).

The page draws a line from the end of the row to an arrow with the name.
That line draws the wire of each block that starts at the name on another
sheet. The name at the `ret=`, such as "LS1 14 / 1", lists the pin at the
end of the row too, but no line runs from there to a block. The row ends
at a contact, at a terminal or at a terminal of a jumper bar. The blocks
are on the sheet of the row, on sheets after it or on sheets before it.
"""

from __future__ import annotations

import re

import pytest
import test_shapes as shapes
from crossed import cross
from stamps import leg_faults
from ways import WAYS

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.page import draw, package
from ferrule.grid.sheet import composed
from ferrule.ids import PinId, TerminalId
from ferrule.style import PRESETS, Style
from ferrule.svg import svg

DEVICES = {
    "LS1": 'LimitSwitch("LS1")',
    "LS2": 'LimitSwitch("LS2")',
    "LS3": 'LimitSwitch("LS3")',
    **{f"R{n}": f'ControlRelay("R{n}").spare("contact")' for n in range(1, 5)},
    "TB": 'Strip("TB", T=Terminals(4, wires=4))',
    "TC": 'Strip("TC", A=Bank(4, wires=4))',
}

ENDS = {
    "contact": ("LS1.no", 'LS1["14"]', PinId("LS1", "14")),
    "terminal": ("LS1.no, TB[1]", "TB[1]", TerminalId("TB", "1")),
    "bar": ("LS1.no, TC[1]", "TC[1]", TerminalId("TC", "1")),
}
"""The parts of the row, the place where it ends as another sheet writes it, and the id of that place."""

ROW = "    with power(P), wire({row}) as X: ...\n    with power(P, ret=X): load(R1)\n"
TWICE = ROW + "    with power(P, ret=X), wire(LS3.no): load(R4)\n"
# A sheet before the row can't name X, so its block starts at the place itself.
AFTER, BEFORE = "    with power(X, ret=N): load(R2)\n", "    with power({place}, ret=N): load(R2)\n"
LAST = "    with power(X, ret=N), wire(LS2.no): load(R3)\n"
FIRST = "    with power({place}, ret=N), wire(LS2.no): load(R3)\n"

LAYOUTS = {
    "one sheet": (ROW + AFTER,),
    "two sheets": (ROW, AFTER),
    "two sheets, the block first": (BEFORE, ROW),
    "three sheets": (ROW, AFTER, LAST),
    "three sheets, the blocks first": (BEFORE, FIRST, ROW),
    "a block on each side": (BEFORE, ROW, LAST),
    "a block here and on another sheet": (ROW + AFTER, LAST),
    "two returns": (TWICE, AFTER),
}
"""The rows of each sheet, in the order of the file."""


def drawing(end: str, sheets: tuple[str, ...]) -> str:
    """Return the text of a drawing with *sheets*, whose row ends as `ENDS` says for *end*."""
    row, place, _ = ENDS[end]
    rows = "".join(f'with Sheet("S{n}"):\n{each}' for n, each in enumerate(sheets, 1))
    rows = rows.replace("{row}", row).replace("{place}", place)
    used = "".join(
        f"    {tag} = {made}\n" for tag, made in DEVICES.items() if re.search(rf"\b{tag}\b", rows)
    )
    return (
        "from ferrule import *\nfrom ferrule.hardware.generic import *\n\n"
        f'P, N = Rail.supply("P", "N")\nwith Location("Main"):\n{used}\n{rows}'
    )


def built_of(text: str) -> BuiltProject:
    """Return the build of *text*, which has no error and no warning but `screw-full`.

    Up to three blocks start at the screw LS1:14, and each has a wire of its own.
    """
    built = ferrule.build(shapes._record(text))
    said = [f.concise() for f in built.findings if f.level != "info" and f.code != "screw-full"]
    assert said == []
    return built


@pytest.mark.parametrize(
    ("end", "sheets", "style"), cross({name: name for name in ENDS}, LAYOUTS, WAYS)
)
def test_the_sheets_of_a_name_that_a_ret_takes_check_clean(
    end: str, sheets: tuple[str, ...], style: Style
) -> None:
    text = drawing(end, sheets)
    shapes.check_grid(text, style)
    built = built_of(text)
    assert [f.concise() for f in package(built, style).findings if f.code != "screw-full"] == []
    for sheet in built.sheets:
        assert leg_faults(composed(built, sheet, style), built) == [], sheet.title


FROM_X = {AFTER: PinId("R2", "A1"), LAST: PinId("LS2", "13")}
"""The first pin of each block that starts at X. The blocks of `BEFORE` and `FIRST` don't name X."""

APART = {
    name: sheets
    for name, sheets in LAYOUTS.items()
    if {ROW, TWICE} & {*sheets} and FROM_X.keys() & {*sheets}
}
"""The layouts where a block starts at X, and each such block is on another sheet than the row."""


@pytest.mark.parametrize("sheets", APART.values(), ids=APART)
@pytest.mark.parametrize("end", ENDS)
def test_the_line_to_the_arrow_draws_the_wire_of_each_block_from_it(
    end: str, sheets: tuple[str, ...]
) -> None:
    built = built_of(drawing(end, sheets))
    row = next(n for n, rows in enumerate(sheets) if rows in (ROW, TWICE))
    whole = composed(built, built.sheets[row])
    (arrow,) = (at for at, cell in whole.cells.items() if cell.token == "arrow")
    link = whole.link(arrow, "W")
    place = ENDS[end][2]
    assert link is not None
    assert {(wire.start, wire.end) for wire in link.wires} == {
        (place, pin) for rows, pin in FROM_X.items() if rows in sheets
    }


@pytest.mark.parametrize("style", PRESETS.values(), ids=PRESETS)
def test_the_line_to_the_arrow_prints_the_color_of_its_wire(style: Style) -> None:
    text = drawing("contact", LAYOUTS["two sheets"]).replace("LS1.no", 'LS1.no("7", color="VIO")')
    built = built_of(text)
    page = next(page for page in package(built, style).pages if page.number == 2)
    # One mark is at the line to the arrow X, and the other at the return of R1.
    assert svg(draw(built, page)).count(">VIO<") == 2
