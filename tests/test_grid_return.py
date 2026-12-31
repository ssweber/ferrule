"""Check how the grid draws the return side of a load (`ferrule.grid`).

An odd return runs the Return pin of a load through contacts to a point.
`tests/return_shapes.py` holds named drawings with one, and a Hypothesis
strategy that composes more. Each drawing must pass every check of the
grid: `problems()` of `tests/test_grid.py`, the cut of
`tests/test_cut.py` and the placement of `tests/test_place.py`.

The usual run composes a fixed set of Hypothesis drawings. `make
test-hypothesis` composes many more, and other ones on each run.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import pytest
import test_shapes as shapes
from crossed import cross
from hypothesis import given, settings
from hypothesis import strategies as st
from return_shapes import RETURNS, THROUGH_A_MODULE, drawing, return_sides
from test_cut import COUNTED, SMALL, cut_clean
from test_grid import (
    PUMP,
    SAMPLE,
    TUMBLER,
    _mutations_are_reported,
    _same_in_both_orders,
    ladders,
    problems,
    turned,
    without,
)
from test_place import pages, same_in_any_order, sound
from ways import WAYS, directed

import ferrule
from ferrule import symbols
from ferrule.built import (
    BOX,
    BuiltBankRef,
    BuiltEnd,
    BuiltPower,
    BuiltProject,
    BuiltRow,
    BuiltSheet,
)
from ferrule.flow import LEVEL, UPRIGHT, Flow
from ferrule.grid.cells import Glyph, Grid
from ferrule.grid.compose import grid
from ferrule.grid.layers import AtSlot, layers
from ferrule.grid.nets import check, nets
from ferrule.grid.page import package
from ferrule.grid.place import place
from ferrule.grid.sheet import composed
from ferrule.ids import PinId
from ferrule.style import PRESETS, STYLE, Style


def build(text: str) -> BuiltProject:
    return ferrule.build(shapes._record(text))


def one(text: str) -> tuple[BuiltProject, BuiltSheet, Grid]:
    built = build(text)
    (sheet,) = ladders(built)
    return built, sheet, grid(built, sheet)


def holds(built: BuiltProject, removals: bool = True, sample: int | None = None) -> None:
    """Assert every rule of the grid on *built*: the check, the cut and the placement.

    *removals* and *sample* go to `problems()`.
    """
    assert ladders(built)
    assert problems(built, removals, sample) == []
    for sheet in ladders(built):
        cut_clean(built, sheet)
        cut_clean(built, sheet, over=COUNTED)
        # The small page cuts most of these drawings, between tracks and between columns.
        cut_clean(built, sheet, SMALL)
        cut_clean(built, sheet, directed(SMALL, UPRIGHT))
        # A block of the iec preset has one rail for each return.
        cut_clean(built, sheet, PRESETS["iec"])
    for flow in (LEVEL, UPRIGHT):
        for found in pages(built, flow):
            sound(found)


def index(found: Grid, text: str) -> int:
    """Return the index of the one glyph of *found* with *text*, or of kind *text*."""
    (i,) = [i for i, g in enumerate(found.glyphs) if text in (g.text, g.kind)]
    return i


def glyph(found: Grid, text: str) -> Glyph:
    return found.glyphs[index(found, text)]


def at(found: Grid, text: str) -> tuple[int, int]:
    """Return the track and the column of the one glyph of *found* with *text*."""
    return glyph(found, text).track, glyph(found, text).column


# ── The named drawings ────────────────────────────────────────────────


@pytest.mark.parametrize("name", sorted(RETURNS))
def test_the_drawing_composes_cuts_and_places_with_no_problem(name: str) -> None:
    holds(build(RETURNS[name]))


@pytest.mark.parametrize(("text", "style"), cross(RETURNS, PRESETS))
def test_the_check_reports_every_mutation_of_the_drawing(text: str, style: Style) -> None:
    _mutations_are_reported(build(text), style)


@pytest.mark.parametrize("flow", [LEVEL, UPRIGHT], ids=["level", "upright"])
@pytest.mark.parametrize("name", sorted(RETURNS))
def test_a_page_of_the_drawing_is_the_same_in_any_order_of_its_glyphs(
    name: str, flow: Flow
) -> None:
    same_in_any_order(build(RETURNS[name]), flow)


def _turned(text: str) -> str | None:
    """Return drawing *text* with its blocks in reverse order, or None when it has one block.

    The `.pin()` lines of the sheet stay after the blocks.
    """
    lines = text.splitlines(keepends=True)
    pinned = [line for line in lines if line.startswith("    R") and ".pin(Return" in line]
    other = turned("".join(line for line in lines if line not in pinned))
    return None if other is None else other + "".join(pinned)


def _picked(text: str) -> bool:
    """Say whether two blocks of drawing *text* have a `ret=` that names one bank of a strip."""
    banks: list[tuple[str, str]] = []

    def walk(body: Sequence[BuiltPower | BuiltRow | BuiltEnd]) -> None:
        for item in body:
            if isinstance(item, BuiltPower) and isinstance(item.ret, BuiltBankRef):
                banks.append((item.ret.device, item.ret.part))
            if not isinstance(item, BuiltEnd):
                walk(item.body)

    for sheet in build(text).sheets:
        walk(sheet.blocks)
    return len(banks) > len(set(banks))


# The drawings with two blocks or more and no `as` name, with their blocks in reverse order.
TURNED = {
    name: other
    for name, text in RETURNS.items()
    if " as " not in text and (other := _turned(text)) is not None
}
# The build picks the terminals of a bank in the order of the file (`ferrule.build`). So when
# two blocks return to one bank, the drawing in reverse order has other wires.
PICKED = {name for name in TURNED if _picked(RETURNS[name])}


def test_some_drawings_have_their_blocks_in_reverse_order() -> None:
    assert len(set(TURNED) - PICKED) >= 3
    assert PICKED


@pytest.mark.parametrize("name", sorted(set(TURNED) - PICKED))
def test_the_drawing_draws_the_same_with_its_blocks_in_reverse_order(name: str) -> None:
    _same_in_both_orders(build(RETURNS[name]), build(TURNED[name]))


@pytest.mark.parametrize("name", sorted(PICKED))
def test_a_drawing_of_two_blocks_on_one_bank_checks_clean_in_reverse_order(name: str) -> None:
    for built in (build(RETURNS[name]), build(TURNED[name])):
        assert problems(built, removals=False) == []


def test_most_of_the_named_drawings_build_with_no_error() -> None:
    clean = [
        name
        for name, text in RETURNS.items()
        if not [f for f in build(text).findings if f.level == "error"]
    ]
    assert len(clean) >= 12


def test_a_drawing_file_declares_only_the_devices_that_its_rows_name() -> None:
    text = drawing("    with power(P, ret=N1):\n        load(R1)\n")
    assert 'ControlRelay("R1")' in text
    assert "LimitSwitch(" not in text and "Strip(" not in text


# ── Where the contacts stand ──────────────────────────────────────────


def test_the_contacts_stand_right_of_their_load_on_its_line_in_the_order_of_the_chain() -> None:
    _, _, found = one(RETURNS["a normally closed contact and a second contact"])
    track, column = at(found, "R1")
    assert column == found.end
    assert at(found, "TS1") == (track, column + 1)
    assert at(found, "LS2") == (track, column + 2)
    assert glyph(found, "TS1").nc and not glyph(found, "LS2").nc


def test_the_line_from_the_last_contact_reaches_the_right_rail() -> None:
    _, _, found = one(RETURNS["one contact to the right rail"])
    (rail,) = [g for g in found.glyphs if g.kind == "rail" and g.text == "N1"]
    assert rail.column > at(found, "LS1")[1]
    # The net of the pin that the line leaves the contact at holds the name of the rail.
    (net,) = [net for net in nets(found) if PinId("LS1", "14") in {p.pin for p in net.ports}]
    assert len([p for p in net.ports if p.pin is None]) == 1


def test_the_right_rail_stands_right_of_the_longest_run_of_contacts() -> None:
    _, _, found = one(RETURNS["a load in an Or row and a load in a row of that row"])
    rails = [g.column for g in found.glyphs if g.kind == "rail" and g.text == "N1"]
    assert at(found, "LS6")[1] == found.end + 2
    assert min(rails) > found.end + 2
    # Both loads stand in the column where the rows end, whatever the run after them.
    assert at(found, "R1")[1] == at(found, "R2")[1] == found.end


def test_a_return_pin_on_two_lines_draws_its_contacts_once() -> None:
    _, _, found = one(RETURNS["a load with one Return pin on two lines"])
    texts = [g.text for g in found.glyphs]
    assert texts.count("LS1") == texts.count("LS2") == 1
    # Both lines of the latch join the line into the first contact.
    (net,) = [net for net in nets(found) if "LS1:13" in {str(p.pin) for p in net.ports}]
    assert [str(p.pin) for p in net.ports].count("LR1:A2") == 2


def test_each_return_to_one_bank_passes_a_terminal_of_its_own() -> None:
    built, _, found = one(RETURNS["two loads through contacts to the bank of ret="])
    assert not [f for f in built.findings if f.level == "error"]
    derived = {g.track: g for g in found.glyphs if g.kind == "derived"}
    assert list(derived) == [at(found, tag)[0] for tag in ("R1", "R2", "R3")]
    assert len({g.text for g in derived.values()}) == 3
    assert all(g.column > at(found, "LS3")[1] for g in derived.values())


def test_a_line_that_ends_on_another_rail_than_ret_ends_at_a_name() -> None:
    _, _, found = one(RETURNS["a contact to another rail than ret="])
    track, column = at(found, "LS1")
    (name,) = [g for g in found.glyphs if g.kind == "return"]
    assert (name.track, name.column, name.text) == (track, column + 1, "N2")


def test_a_contact_that_the_build_could_not_put_on_the_line_is_drawn_with_no_line() -> None:
    built, _, found = one(RETURNS["a breaker of three poles as a contact"])
    assert [f.code for f in built.findings if f.level == "error"]
    track, column = at(found, "R1")
    assert at(found, "CB1") == (track, column + 1)
    assert found.cells[track, column + 1].ports == ()


# ── A return through a terminal module ────────────────────────────────

# The number of each output of PLC1 with the pins on its line through the module ZL1: the terminal
# of the module and the core of the cable, the two pins of PLC1, and the core and the terminal.
THROUGH = {
    2: ["ZL1:V1", "ZL1:P1-12", "PLC1:V1", "PLC1:Y2", "ZL1:P1-14", "ZL1:Y2"],
    5: ["ZL1:V2", "ZL1:P1-17", "PLC1:V2", "PLC1:Y5", "ZL1:P1-18", "ZL1:Y5"],
}


def _pins_of(found: Grid, *tags: str) -> list[list[str]]:
    """Return the pins of the devices *tags* on each track of *found*, in the order of the columns."""
    lines: dict[int, list[str]] = {}
    for (track, _), cell in sorted(found.cells.items()):
        pins = (p.pin for p in (cell.w, cell.e) if p is not None)
        named = [str(pin) for pin in pins if str(pin).partition(":")[0] in tags]
        lines.setdefault(track, []).extend(named)
    return list(lines.values())


@pytest.mark.parametrize("way", sorted(WAYS))
@pytest.mark.parametrize("name", THROUGH_A_MODULE)
def test_a_return_through_a_module_draws_its_terminals_and_its_cable(name: str, way: str) -> None:
    text = RETURNS[f"through a module: {name}"]
    built = build(text)
    assert [f.code for f in built.findings if f.level in ("error", "warning")] == []
    # The pages add no finding to those of the build, so none has a `page-mismatch`.
    assert [f for f in package(built, WAYS[way]).findings if f not in built.findings] == []
    (sheet,) = ladders(built)
    found = composed(built, sheet, WAYS[way])
    lines = _pins_of(found, "ZL1", "PLC1")
    for n in (n for n in THROUGH if f"PLC1.y[{n}]" in text):
        assert any(THROUGH[n] == pins[i : i + 6] for pins in lines for i in range(len(pins)))
    # Each pin of the cable stands on the sheet once, also those that no row uses.
    held = [pin for pins in lines for pin in pins if pin.startswith("ZL1:P1-")]
    assert sorted(held) == sorted(f"ZL1:P1-{n}" for n in range(1, 21))


@pytest.mark.parametrize("way", sorted(WAYS))
def test_a_return_and_a_header_draw_the_same_line_through_a_module(way: str) -> None:
    block = "    with power(P, ret=N1):\n"
    header = block + "        with wire(PLC1.y[2]): load(R1)\n"
    back = block + "        load(R1)\n    R1.pin(Return, And(PLC1.y[2], N1))\n"
    drawn = []
    for rows in (header, back):
        built = build(drawing(rows, module=True))
        (sheet,) = ladders(built)
        found = composed(built, sheet, WAYS[way])
        track = next(t for (t, _), c in found.cells.items() if c.e and str(c.e.pin) == "PLC1:Y2")
        glyphs = [g for g in found.glyphs if g.track <= track < g.track + g.lines]
        glyphs = sorted((g for g in glyphs if g.device in ("ZL1", "PLC1")), key=lambda g: g.column)
        drawn.append([(g.symbol, g.device, g.part, g.parts, g.pins, g.spares) for g in glyphs])
    assert drawn[0] == drawn[1]
    assert len(drawn[0]) == 5


# Sensor PX1 plugs into a box of terminals by an extension. A wire to it lands on the box.
FIELD_BOX = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.parts import Attach

P, N = Rail.supply("P", neutral="N", volts="24vdc")

class Box(Strip, connector=M12_4):
    part = "B-1"
    S = Terminals(["1", "3", "4"])
    port = Attach("1", "3", "4", kind="connector", numbers=["1", "3", "4"])
class Ext(Extension, connector=M12_4):
    part = "E-1"
class Prox(Sensor, connector=M12_4):
    part = "PX-1"

with Location("Main"):
    R1 = ControlRelay("R1").spare("contact")
    PX1 = Prox("PX1")
    BOX1 = Box("BOX1").mount(port=[Ext(), PX1])
with Sheet("S"):
    with power(P, ret=N):
"""


@pytest.mark.parametrize("way", sorted(WAYS))
@pytest.mark.parametrize(
    "rows",
    [
        "        with wire(PX1): load(R1)\n",
        "        load(R1)\n    R1.pin(Return, And(PX1, N))\n    PX1.pin(Return, N)\n",
    ],
    ids=["a header", "a return"],
)
def test_a_line_through_a_sensor_on_a_field_box_draws_the_terminals_of_the_box(
    rows: str, way: str
) -> None:
    built = build(FIELD_BOX + rows)
    assert built.errors == []
    assert [f for f in package(built, WAYS[way]).findings if f not in built.findings] == []
    (sheet,) = ladders(built)
    lines = _pins_of(composed(built, sheet, WAYS[way]), "PX1", "BOX1")
    assert ["BOX1:BN", "PX1:BN", "PX1:BK", "BOX1:BK"] in lines


@pytest.mark.parametrize(
    "rows",
    [
        "        with wire(PLC1.y[5], LS1.no): load(R1)\n",
        "        load(R1)\n    R1.pin(Return, And(PLC1.y[5], LS1.no, N1))\n",
    ],
    ids=["a header", "a return"],
)
def test_the_check_asks_for_the_terminal_where_a_core_ends(rows: str) -> None:
    # LS1.no is in two rows, so the build leaves it off the second line. No wire of the build then
    # ends at ZL1:Y5, but the core of PLC1:Y5 still does.
    first = "    with power(P, ret=N1):\n        with wire(LS1.no): load(R2)\n"
    built, sheet, found = one(drawing(first + rows, module=True))
    assert [f.code for f in built.findings if f.level == "error"][:1] == ["contact-twice"]
    assert check(found, built, sheet) == []
    last = next(
        k for k, g in enumerate(found.glyphs) if g.device == "ZL1" and g.pins == (("Y5", None),)
    )
    assert [f.text for f in check(without(found, last), built, sheet)] == [
        "ZL1:Y5, the end of the core for PLC1:Y5"
    ]


def test_an_input_that_two_points_reach_keeps_the_terminal_of_its_module() -> None:
    rows = "".join(f"    with power({p}, ret=N1): sense(PLC1.x[1])\n" for p in "PQ")
    text = drawing(rows, module=True).replace('"X1", ', "", 1)
    built, sheet, found = one(text)
    assert "rows-joined" in [f.code for f in built.findings]
    assert check(found, built, sheet) == []
    assert ["ZL1:X1", "ZL1:P1-2", "PLC1:X1"] in _pins_of(found, "ZL1", "PLC1")


def _columns_of(found: Grid) -> dict[str, set[int]]:
    """Return the columns that each pin of *found* stands in."""
    columns: dict[str, set[int]] = {}
    for (_, column), cell in found.cells.items():
        for port in (cell.w, cell.e):
            if port is not None and port.pin is not None:
                columns.setdefault(str(port.pin), set()).add(column)
    return columns


def test_the_free_pins_of_a_module_stand_under_the_line_of_the_return() -> None:
    _, _, found = one(RETURNS["through a module: the drawing of issue 641"])
    columns = _columns_of(found)
    # C1 is on no row. Each of its three places stands under the place of the same kind for V1.
    assert columns["ZL1:C1"] == columns["ZL1:V1"]
    assert columns["ZL1:P1-1"] == columns["ZL1:P1-12"]
    assert columns["PLC1:C1"] == columns["PLC1:V1"]


# The Return pin of the load is on the cable of the module, and its other pin is not.
CARD_LOAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import ZL_C0_CBL20, ZL_RTB20
from ferrule.parts import Attach, Load

P, N = Rail.supply("P", neutral="N", volts="24vdc")
PINS = [f"T{n}" for n in range(1, 21)]

class Card(Device):
    part = "CARD"
    terminals = ("A1", *PINS)
    coil = Load("A1", Return("T2"), symbol="coil", default=True)
    io = Attach(*PINS, kind="click-20", plug=True, numbers=[str(n) for n in range(1, 21)])

with Location("Main"):
    K1 = Card("K1").spare("T1", *PINS[2:])
    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), K1])
with Sheet("S"):
    with power(P, ret=N): load(K1)
"""


@pytest.mark.parametrize("way", sorted(WAYS))
def test_the_free_pins_of_a_module_stand_under_the_return_pin_of_a_load(way: str) -> None:
    built = build(CARD_LOAD)
    assert built.errors == []
    assert [f for f in package(built, WAYS[way]).findings if f not in built.findings] == []
    (sheet,) = ladders(built)
    columns = _columns_of(composed(built, sheet, WAYS[way]))
    assert columns["ZL1:T3"] == columns["ZL1:T2"]
    assert columns["K1:T3"] == columns["K1:T2"]


# ── What the check asks for ───────────────────────────────────────────


@pytest.mark.parametrize(
    ("name", "text", "kind"),
    [
        ("one contact to the right rail", "LS1", "part"),
        ("a normally closed contact and a second contact", "TS1", "part"),
        ("a contact and a terminal", "terminal", "terminal"),
        ("two loads through contacts to the bank of ret=", "TB-42", "derived"),
        ("a contact to another rail than ret=", "return", "return"),
    ],
)
def test_the_check_reports_a_glyph_of_the_return_side_that_the_page_leaves_out(
    name: str, text: str, kind: str
) -> None:
    built, sheet, found = one(RETURNS[name])
    assert glyph(found, text).kind == kind
    assert check(without(found, index(found, text)), built, sheet)


def test_a_page_without_a_contact_of_the_return_side_fails_the_check() -> None:
    built, sheet, found = one(RETURNS["one contact to the right rail"])
    assert check(found, built, sheet) == []
    fewer = without(found, index(found, "LS1"))
    assert check(fewer, built, sheet)


def test_a_page_without_a_terminal_of_the_return_side_fails_the_check() -> None:
    built, sheet, found = one(RETURNS["a contact and a terminal"])
    assert check(found, built, sheet) == []
    fewer = without(found, index(found, "terminal"))
    assert check(fewer, built, sheet)


def _cut_after(found: Grid, at: tuple[int, int]) -> Grid:
    """Return *found* with the line that leaves the E side of the cell *at* taken off that cell."""
    cells = dict(found.cells)
    cells[at] = replace(cells[at], sides=cells[at].sides.replace("E", ""))
    beside = (at[0], at[1] + 1)
    other = cells.get(beside)
    if other is not None and "W" in other.sides:
        left = other.sides.replace("W", "")
        if other.token == "wire" and len(left) < 2:
            del cells[beside]
        else:
            cells[beside] = replace(other, sides=left)
    return replace(found, cells=cells)


@pytest.mark.parametrize("name", sorted(RETURNS))
def test_the_check_reports_a_last_contact_whose_line_goes_no_further(name: str) -> None:
    built, sheet, found = one(RETURNS[name])
    # The last contact of a line is its rightmost part. A drawing in error can have no wire
    # between two contacts, so only the line out of the last one is sure to be asked for.
    last: dict[int, int] = {}
    for (track, column), cell in found.cells.items():
        if cell.token == "part" and column > found.end and "E" in cell.sides:
            last[track] = max(last.get(track, column), column)
    for at in last.items():
        assert check(_cut_after(found, at), built, sheet), at


def test_a_header_cell_of_the_last_contact_does_not_stand_in_for_the_cell_of_the_return() -> None:
    # The header draws LS1 with a name of the point after it. Before the rule asked each
    # cell right of the loads to land, that cell alone satisfied the check.
    name = "a contact that a header with a name and no body names too"
    built, sheet, found = one(RETURNS[name])
    places = [
        at for at, c in found.cells.items() if any(p.pin == PinId("LS1", "14") for p in c.ports)
    ]
    assert len(places) == 2
    (right,) = [at for at in places if at[1] > found.end]
    faults = check(_cut_after(found, right), built, sheet)
    assert "the name that LS1:14 returns to" in [f.text for f in faults]


# ── The symbol of a load with a return ────────────────────────────────

DC_LOAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load


class DcLoad(Device):
    windings = Load("+", Return("-"), symbol="{symbol}", default=True)


P, M = Rail.supply("P", "M", volts="24vdc")
with Location("Main"):
    FU1 = Fuse("FU1")
with Location("Field"):
    M1 = DcLoad("M1")
with Sheet("S"):
    with power(P, ret=M), wire(FU1("5")): load(M1)
"""


@pytest.mark.parametrize(("symbol", "style"), cross({n: n for n in sorted(symbols.NAMES)}, WAYS))
def test_a_load_with_a_return_draws_with_any_symbol_on_every_page_style(
    symbol: str, style: Style
) -> None:
    built = build(DC_LOAD.format(symbol=symbol))
    # The load states no draw, so the build can't rate the fuse.
    assert [f.code for f in built.findings] == ["rating-missing"]
    drawn = package(built, style)
    assert drawn.findings == ()
    (page,) = drawn.pages
    # The symbol of a potentiometer has a place for its wiper, and this load has no output for it.
    outputs = symbols.entry(symbol, style.symbol_set).outputs
    assert glyph(page.placed.grid, "M1").symbol == ("box" if outputs else symbol)


@pytest.mark.parametrize("style", WAYS.values(), ids=WAYS)
def test_a_24_vdc_motor_stands_between_its_supply_and_its_return(style: Style) -> None:
    drawn = package(build(DC_LOAD.format(symbol="motor")), style)
    (page,) = drawn.pages
    placed = page.placed
    motor = index(placed.grid, "M1")
    names = {
        entry.at.pin: entry.text
        for entry in placed.entries
        if isinstance(entry.at, AtSlot) and entry.at.glyph == motor and entry.at.name == "pin"
    }
    assert names == {"in": "+", "out": "-"}


# ── The symbol of a part that no set lists ────────────────────────────

ODD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact


class Odd(Device):
    contact = Contact(no=("1", "2"), symbol="lmit_switch", default=True)


P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
with Location("Main"):
    S1 = Odd("S1")
    R1 = ControlRelay("R1").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        with wire(S1): load(R1)
"""


def test_every_symbol_set_lists_the_box() -> None:
    assert BOX in symbols.NAMES
    for entries in symbols.SYMBOLS.values():
        assert BOX in entries


def test_the_build_gives_a_part_with_an_unlisted_symbol_the_box_and_warns() -> None:
    built = build(ODD)
    assert [(f.code, f.level) for f in built.findings] == [("symbol-unknown", "warning")]
    (device,) = [d for d in built.devices if d.tag == "S1"]
    assert [part.symbol for part in device.parts] == ["box"]
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    assert glyph(found, "S1").symbol == "box"
    assert glyph(found, "R1").symbol == "coil"
    # The sheet composes, cuts and places as any other.
    holds(built)


def test_every_part_of_a_build_has_a_symbol_that_every_set_lists() -> None:
    builds = [build(ODD), *(build(text) for text in RETURNS.values())]
    builds += [ferrule.build(ferrule.record(path)) for path in (TUMBLER, PUMP)]
    for built in builds:
        assert {p.symbol for d in built.devices for p in d.parts} <= symbols.NAMES


def test_a_type_that_writes_the_box_as_its_symbol_gets_no_warning() -> None:
    # "box" is a listed name, so a type can ask for the box.
    built = build(ODD.replace("lmit_switch", "box"))
    assert list(built.findings) == []
    (sheet,) = ladders(built)
    assert glyph(grid(built, sheet), "S1").symbol == "box"


def test_a_grid_made_by_hand_with_a_symbol_that_the_set_does_not_list_is_refused() -> None:
    built = build(ODD)
    (sheet,) = ladders(built)
    found = grid(built, sheet)
    at = index(found, "S1")
    glyphs = tuple(
        replace(g, symbol="lmit_switch") if i == at else g for i, g in enumerate(found.glyphs)
    )
    odd = replace(found, glyphs=glyphs)
    with pytest.raises(LookupError, match="S1: the symbol set has no symbol 'lmit_switch'"):
        place(odd, layers(odd, built, STYLE), STYLE)


# ── Composed drawings ─────────────────────────────────────────────────

# How many composed drawings the usual run composes. They are the same on every run.
BOUNDED = 40
# How many composed drawings `make test-hypothesis` composes, in SHARDS tests of
# MANY // SHARDS each, so that the workers can run them at the same time.
MANY = 1200
SHARDS = 6


def test_a_fixed_set_of_composed_drawings_holds_every_rule_of_the_grid() -> None:
    # Hypothesis's pytest plugin puts the `hypothesis` marker on every test that `given`
    # decorates, and the usual run leaves that marker out. So `given` decorates a function
    # inside this test, as in tests/test_shapes.py.
    @settings(
        max_examples=BOUNDED,
        derandomize=True,
        database=None,
        deadline=None,
        suppress_health_check=shapes.SLOW,
    )
    @given(return_sides())
    def run(text: str) -> None:
        # The fixed set takes each glyph away on one drawing in 4, to keep the usual run short.
        seen.append(text)
        holds(build(text), removals=len(seen) % 4 == 0)

    seen: list[str] = []

    run()
    # Most of the set has a contact on the return side.
    assert sum(".pin(Return, And(" in text for text in seen) > BOUNDED // 2


@pytest.mark.parametrize("shard", range(SHARDS))
@settings(max_examples=MANY // SHARDS, deadline=None, suppress_health_check=shapes.SLOW)
@given(text=st.one_of(return_sides(), return_sides(module=True)))
def test_every_composed_drawing_holds_every_rule_of_the_grid(shard: int, text: str) -> None:
    holds(build(text), sample=SAMPLE)
