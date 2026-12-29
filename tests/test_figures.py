"""The figures of each device drawn as a block.

The tests read the figures that `ferrule.grid.page` places on each page of
a package, and the shapes that `oracle.drawn_figures()` measures in the
drawn page. `check()` asserts what must hold of every figure.
"""

from __future__ import annotations

from dataclasses import replace
from itertools import count
from pathlib import Path

import oracle
import page_checks
import pytest
from one_plc_sheet import tumbler_with_one_plc_sheet
from page_drawings import TWO_SHEETS, card
from refused import class_mistake
from test_build import TUMBLER, build_all, build_text
from ways import WAYS, directed

import ferrule
import ferrule.grid.page
import ferrule.hardware.automationdirect as automationdirect
import ferrule.hardware.generic as generic
from ferrule.board import Short
from ferrule.built import BuiltProject
from ferrule.device import Device
from ferrule.figures import FigurePlace, TerminalPlace, board, spot
from ferrule.flow import LEVEL, UPRIGHT, Flow
from ferrule.grid.layers import AtSlot
from ferrule.grid.page import Package, Page, draw, package
from ferrule.grid.refs import PART_KINDS, references, room
from ferrule.grid.sheet import composed
from ferrule.ids import PinId, RailId
from ferrule.scene import Circle, Group, Text
from ferrule.style import PRESETS, STYLE, Style
from ferrule.xref import cite

PUMP = Path(__file__).parent.parent / "examples/pump/pump.py"

# These tests read references by zone, so they draw with the border of the iec preset.
ZONES = Style(border="zones")
"""The border of the iec preset, with no look."""


@pytest.fixture(scope="module")
def tumbler() -> tuple[BuiltProject, Package]:
    """Return Tumbler with the rows of PLC1 on one sheet, and its pages (`one_plc_sheet`)."""
    source = tumbler_with_one_plc_sheet()
    built = ferrule.build(ferrule.record(TUMBLER, source=source))
    return built, package(built, ZONES)


def figure(found: Package, label: str, device: str) -> FigurePlace:
    """Return the figure of *device* on page *label*."""
    (place,) = [f for f in found.page(label).figures if f.device == device]
    return place


def terminal_of(found: FigurePlace, pin: str) -> TerminalPlace:
    """Return the terminal of *pin* on the figure."""
    terminal = found.terminal(pin)
    assert terminal is not None
    return terminal


def beside(found: FigurePlace, pin: str) -> list[str]:
    """Return what the figure prints outside its body at *pin*: the name, then the zone."""
    terminal = found.terminal(pin)
    assert terminal is not None
    out = [
        text.text
        for text in found.texts
        if text.role in ("number", "xref")
        and abs(text.y - terminal.y) < STYLE.figure_pitch / 2
        and (text.x < found.box.x or text.x > found.box.x + found.box.w)
        and (text.x < found.box.x) == (terminal.side == "west")
    ]
    return out + ([terminal.zone.text] if terminal.zone is not None else [])


def group_texts(group: Group) -> list[str]:
    return [item.text for item in group.items if isinstance(item, Text)]


def figure_groups(built: BuiltProject, found: Package, label: str) -> dict[str, Group]:
    """Return the group of each figure that the drawing of page *label* holds, by its device."""
    scene = draw(built, found.page(label))
    return {
        dict(item.data)["figure"]: item
        for item in scene.items
        if isinstance(item, Group) and item.classes == ("figure",)
    }


def figure_lines(page: Page, device: str, part: str) -> list[bool]:
    """Return, for each reference under part *part* of *device* on *page*, whether it names a figure."""
    put, grid = page.placed, page.placed.grid
    return [
        entry.mark == "figure"
        for entry in put.entries
        if entry.layer == "references"
        and entry.text
        and isinstance(entry.at, AtSlot)
        and grid.glyphs[entry.at.glyph].kind in PART_KINDS
        and (grid.glyphs[entry.at.glyph].device, grid.glyphs[entry.at.glyph].part) == (device, part)
    ]


def rail_zones(page: Page) -> list[str]:
    """Return the name of each rail of *page* that names a supply output, with its reference."""
    put, grid = page.placed, page.placed.grid
    return [
        f"{grid.glyphs[entry.at.glyph].text} {entry.text}"
        for entry in put.entries
        if entry.layer == "references"
        and entry.text
        and isinstance(entry.at, AtSlot)
        and grid.glyphs[entry.at.glyph].kind == "rail"
    ]


def rows_left_of_figures(page: Page) -> None:
    """Assert that every row of *page* ends left of its figures."""
    if not page.figures or not page.placed.grid.glyphs:
        return
    left = min(found.ink.x for found in page.figures)
    right = max(g.box.x + g.box.w for g in page.placed.glyphs)
    assert right <= left - ZONES.figure_gap + 1e-6, page.label


def check(built: BuiltProject, found: Package) -> None:
    """Assert what must hold of every figure of *found*."""
    assert [f for f in found.findings if f.level == "error"] == []
    for page in found.pages:
        # The note of a drawing with errors stands in the margin, outside the frame.
        scene = draw(built, replace(page, note=""))
        assert not page.placed.problems, page.label
        assert oracle.outside_frame(scene) == [], page.label
        assert [d.device for d in oracle.drawn_figures(scene, ZONES)] == [
            f.device for f in page.figures
        ]
        rows_left_of_figures(page)
    assert page_checks.package_faults(built, found, ZONES) == []


@pytest.mark.parametrize("path", [TUMBLER, PUMP], ids=["tumbler", "pump"])
def test_the_figures_of_an_example_pass_every_check(path: Path) -> None:
    built = ferrule.build(ferrule.record(path))
    check(built, package(built, ZONES))


def test_tumbler_draws_each_block_on_each_page_whose_rows_draw_it(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler
    # Sheet 4 draws the coils of R5-8 and sheet 6 its contacts, so each draws its figure.
    assert {page.label: [f.device for f in page.figures] for page in found.pages} == {
        "2": ["PWS1"],
        "3": [],
        "3.1": [],
        "4": ["PLC1", "R5-8"],
        "5": ["AI2"],
        "6": ["R5-8"],
        "7": ["HMI1"],
        "8": [],
        "9": [],
    }
    # Each figure draws every terminal of its device, in the order of the module.
    for page in found.pages:
        for place in page.figures:
            (device,) = [d for d in built.devices if d.tag == place.device]
            assert sorted(t.pin for t in place.terminals) == sorted(device.points)
            assert place.rest == () and place.note is None


def test_a_figure_stands_at_the_top_of_the_right_edge_with_the_next_one_under_it(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    _, found = tumbler
    plc, relays = figure(found, "4", "PLC1"), figure(found, "4", "R5-8")
    inner = STYLE.margin + STYLE.zone_band
    right = STYLE.page_width - inner - STYLE.figure_edge
    # Each body is on the grid of the rows, so a figure stands less than
    # one unit left of the edge, and less than one unit below the place that the gaps give.
    unit = STYLE.grid
    assert right - unit < plc.ink.x + plc.ink.w <= right + 1e-6
    assert right - unit < relays.ink.x + relays.ink.w <= right + 1e-6
    top = inner + STYLE.figure_top
    assert top - 1e-6 <= plc.ink.y < top + unit
    under = plc.ink.y + plc.ink.h + STYLE.figure_gap
    assert under - 1e-6 <= relays.ink.y < under + unit


def test_a_terminal_prints_its_points_name_and_the_zone_of_the_row_that_draws_it(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    _, found = tumbler
    plc = figure(found, "4", "PLC1")
    # A row of sheet 4 draws X1 and Y4.
    assert beside(plc, "X1") == ["1", "(4-B-7)"]
    # This zone is a copy of the grid's own output, not a value read from the PDF.
    assert beside(plc, "Y4") == ["12", "(4-H-3)"]
    # The rows draw V1 in four places. The figure names the first.
    assert beside(plc, "V1") == ["24vdc", "(4-F-3)"]
    # `.pin()` wires C1, and no row draws it.
    assert beside(plc, "C1") == ["0vdc"]
    # `.spare()` leaves X7 open.
    assert beside(plc, "X7") == ["spare"]
    # A cable lands on ETH, so it has no point and no stub. GRD ends at an earth mark.
    assert beside(plc, "ETH") == [] and terminal_of(plc, "ETH").point is None
    assert beside(plc, "GRD") == [] and terminal_of(plc, "GRD").earth
    relays = figure(found, "4", "R5-8")
    # Sheet 4 draws the coil on 5, and sheet 6 the contact on 9 and 13.
    assert beside(relays, "5") == ["9", "(4-F-7)"]
    assert beside(relays, "13") == ["24vac-A", "(6-B-2)"]


def on_sheet(place: FigurePlace, sheet: str) -> list[str]:
    """Return the pins of the figure whose location is a row of *sheet*."""
    zones = {t.pin: t.zone.text for t in place.terminals if t.zone is not None}
    return [pin for pin, zone in zones.items() if zone.startswith(f"({sheet}-")]


def test_a_terminal_names_a_row_of_its_own_page_first(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    _, found = tumbler
    plc = figure(found, "4", "PLC1")
    assert on_sheet(plc, "4") == [
        *("X1", "X2", "X3", "X4", "X5", "X6"),
        *("V1", "Y1", "Y2", "Y3", "Y4"),
    ]
    # Sheet 4 draws the coils of R5-8, and sheet 6 draws its contacts.
    relays = figure(found, "4", "R5-8")
    assert on_sheet(relays, "4") == ["1", "2", "3", "4", "5", "6", "7", "8"]
    contacts = figure(found, "6", "R5-8")
    assert on_sheet(contacts, "6") == [*("9", "13", "10", "14", "11", "15", "12", "16")]
    # No row on sheet 6 draws pin 5, so both figures name its row on sheet 4.
    assert beside(contacts, "5") == beside(relays, "5") == ["9", "(4-F-7)"]
    supply = figure(found, "2", "PWS1")
    assert on_sheet(supply, "2") == ["L1", "L2", "L3"]


def test_the_types_side_lists_put_each_terminal_on_its_face(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    _, found = tumbler
    supply = figure(found, "2", "PWS1")
    assert {t.pin: t.side for t in supply.terminals} == {
        "L1": "west",
        "L2": "west",
        "L3": "west",
        "+": "east",
        "-": "east",
        "PE": "east",
    }
    # A terminal stands inside its face, and the terminals of a face are `figure_pitch` apart.
    west = [t for t in supply.terminals if t.side == "west"]
    assert {t.x for t in west} == {supply.box.x + STYLE.figure_terminal}
    steps = [b.y - a.y for a, b in zip(west, west[1:], strict=False)]
    assert steps == pytest.approx([STYLE.figure_pitch] * 2)
    east = [t for t in supply.terminals if t.side == "east"]
    assert {t.x for t in east} == {supply.box.x + supply.box.w - STYLE.figure_terminal}
    # The HMI states no side lists, so every terminal is on the west face, in module order.
    hmi = figure(found, "7", "HMI1")
    assert [(t.pin, t.side) for t in hmi.terminals] == [
        ("+", "west"),
        ("-", "west"),
        ("PF", "west"),
        ("GND", "west"),
        ("ETH", "west"),
    ]


def test_a_fitted_jumper_is_a_link_with_a_dot_on_each_terminal_and_a_hop_over_the_others(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler
    relays = figure(found, "4", "R5-8")
    at = {t.pin: t for t in relays.terminals}
    # 1-2-3-4 are next to each other. 13-14-15 pass 10 and 11, which they do not join.
    by_dots = {tuple(sorted(y for _, y in j.dots)): j for j in relays.jumpers}
    commons = by_dots[tuple(at[pin].y for pin in ("1", "2", "3", "4"))]
    assert commons.hops == ()
    contacts = by_dots[tuple(sorted(at[pin].y for pin in ("13", "14", "15")))]
    assert sorted(y for _, y in contacts.hops) == sorted(at[pin].y for pin in ("10", "11"))
    assert len(relays.jumpers) == 2
    # Each link is upright, outside the face, between the face and the ends of the stubs.
    for jumper, side in ((commons, "west"), (contacts, "east")):
        (x1, _), (x2, _) = jumper.ends
        assert x1 == x2
        face, end = (
            at["1" if side == "west" else "13"].face()[0],
            at["1" if side == "west" else "13"].end()[0],
        )
        assert min(face, end) < x1 < max(face, end)
    # The supplied link 15-16 is not fitted, so no jumper reaches 16.
    assert not any(link.fitted for link in built.links if set(link.pins) == {"15", "16"})
    assert all(at["16"].y not in [y for _, y in j.dots] for j in relays.jumpers)


def test_a_box_of_a_block_alone_in_its_column_prints_the_line_itself(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    _, found = tumbler
    for label, device, part in (
        ("2", "PWS1", "input"),
        ("5", "AI2", "tc[1]"),
        ("7", "HMI1", "power"),
    ):
        assert figure_lines(found.page(label), device, part) == [True]


def test_a_part_with_the_lines_of_a_coil_or_a_contact_prints_no_line_to_its_figure(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    # The row stays as tall as it is without the figure, and sheet 4 stays on one page.
    _, found = tumbler
    lines = figure_lines(found.page("6"), "R5-8", "ch[1]")
    assert lines and not any(lines)
    # The references of the coil stand in its contact list, and nothing stands under the coil.
    assert figure_lines(found.page("4"), "R5-8", "coil[1]") == []
    labels = [page.label for page in found.pages]
    assert labels == ["2", "3", "3.1", "4", "5", "6", "7", "8", "9"]


def test_a_rails_name_goes_on_with_the_zone_of_its_supply_output(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    _, found = tumbler
    assert rail_zones(found.page("3")) == ["PWS1 / 24vdc (2-A-13)", "PWS1 / 0vdc (2-A-13)"]
    # A rail that starts at a bank names the strip, and no supply output.
    assert rail_zones(found.page("4")) == []
    # T1 has no figure, and its outputs feed TB3 on their own sheet.
    assert rail_zones(found.page("2")) == []


def fed_from_t1() -> BuiltProject:
    """Return Tumbler with the rows of sheet 6 fed from the outputs of T1, and not from TB3."""
    text = tumbler_with_one_plc_sheet()
    fed = text.replace("with power(TB3.A, ret=TB3.B):", "with power(AC_24V_A, ret=AC_24V_B):")
    assert fed != text
    return ferrule.build(ferrule.record(TUMBLER, source=fed))


def test_the_rails_of_a_transformer_print_the_zones_of_the_arrows_at_its_symbol() -> None:
    zones = [z for z in rail_zones(package(fed_from_t1(), ZONES).page("6")) if z.startswith("T1")]
    assert zones == ["T1 / 24vac-A (2-F-8)", "T1 / 24vac-B (2-G-8)"]


TWO_SUPPLIES = """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Panel"):
{supplies}
    K1 = ControlRelay("K1").spare("contact")
with Sheet("Power"):
    with power(L1, L2, L3):
        load(PS1)
        load(PS2)
with Sheet("Control"):
    with power(DC_24V, ret=DC_0V):
        load(K1)
"""
PS1 = """\
    PS1 = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc", phases=3).pin(Earth, PE)
    DC_24V, DC_0V = PS1.pos("24vdc"), PS1.neg("0vdc")
"""
PS2 = '    PS2 = PowerSupply("PS2", volts_in="480vac", volts_out="24vdc", phases=3)\n'
PS2_PINS = '    PS2.pin(Earth, PE).pin("-", DC_0V).spare("+")\n'


@pytest.mark.parametrize("supplies", [PS1 + PS2, PS2 + PS1], ids=["PS1 first", "PS2 first"])
def test_a_rails_name_prints_the_zone_of_the_supply_that_it_names(
    tmp_path: Path, supplies: str
) -> None:
    # PS2's minus is on the 0 V rail that PS1 names. The order of the declarations does
    # not change which output the name "PS1 / 0vdc" stands for.
    supplies += PS2_PINS
    path = tmp_path / "panel.py"
    path.write_text(TWO_SUPPLIES.format(supplies=supplies), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert [f for f in built.findings if f.level == "error"] == []
    found = package(built, ZONES)
    check(built, found)
    one, two = (figure(found, "2", tag) for tag in ("PS1", "PS2"))

    def zone(place: FigurePlace, pin: str) -> str:
        return cite(spot("2", terminal_of(place, pin)), ZONES)

    assert zone(one, "-") != zone(two, "-")
    assert terminal_of(one, "-").point == terminal_of(two, "-").point
    assert rail_zones(found.page("3")) == [
        f"PS1 / 24vdc {zone(one, '+')}",
        f"PS1 / 0vdc {zone(one, '-')}",
    ]


def test_the_sheet_draws_a_figure_as_one_group_with_a_group_for_each_terminal(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler
    groups = figure_groups(built, found, "2")
    assert list(groups) == ["PWS1"]
    group = groups["PWS1"]
    said = {"PWS1", "PSR-24-120-3", "L1", "L2", "L3", "+", "-", "PE", "24vdc", "0vdc"}
    assert said <= set(group_texts(group))
    place = figure(found, "2", "PWS1")
    # Each terminal is a group of its own, with the pin and its point.
    pins = [item for item in group.items if isinstance(item, Group)]
    assert [item.classes for item in pins] == [("pin",)] * len(place.terminals)
    assert [dict(item.data) for item in pins] == [
        {"pin": f"PWS1:{t.pin}"} | ({"point": str(t.point)} if t.point else {})
        for t in place.terminals
    ]
    for item, terminal in zip(pins, place.terminals, strict=True):
        (circle,) = [shape for shape in item.items if isinstance(shape, Circle)]
        assert (circle.cx, circle.cy) == (terminal.x, terminal.y)
    # The oracle reads the same figure from the shapes alone.
    (drawn,) = oracle.drawn_figures(draw(built, found.page("2")), ZONES)
    assert [pin.pin for pin in drawn.pins] == [f"PWS1:{t.pin}" for t in place.terminals]
    assert "(2-E-7)" in [pin.zone for pin in drawn.pins]
    # The shapes of the figure fill no more than the room that the page kept for it.
    x, y, w, h = drawn.box
    ink = place.ink
    assert ink.x <= x + oracle.EPS and ink.y <= y + oracle.EPS
    assert x + w <= ink.x + ink.w + oracle.EPS and y + h <= ink.y + ink.h + oracle.EPS


SHOWN = 'with Sheet("Control"{show}):'


def shown(tmp_path: Path, show: str) -> tuple[BuiltProject, Package]:
    """Return Tumbler with *show* on its sheet "Control", built and drawn as a package."""
    text = tumbler_with_one_plc_sheet()
    assert SHOWN.format(show="") in text
    text = text.replace(SHOWN.format(show=""), SHOWN.format(show=show))
    built = build_text(tmp_path, text, "tumbler.py")[1]
    return built, package(built, ZONES)


def box_references(page: Page, device: str) -> list[tuple[list[str], str]]:
    """Return the pins and the reference to its figures of each box of *device* on *page*."""
    grid = page.placed.grid
    return [
        ([str(pin) for pin in page_checks.ports(grid, grid.glyphs[entry.at.glyph])], entry.text)
        for entry in page.placed.entries
        if entry.layer == "references"
        and entry.mark == "figure"
        and isinstance(entry.at, AtSlot)
        and grid.glyphs[entry.at.glyph].device == device
    ]


def cites_of(found: Package, device: str, pin: str) -> list[str]:
    """Return the reference to the terminal of *pin* on each figure of *device*, in page order."""
    return [
        cite(spot(page.label, terminal), ZONES)
        for page in found.pages
        for place in page.figures
        if place.device == device
        for terminal in place.terminals
        if terminal.pin == pin
    ]


def test_show_places_one_group_of_a_block_and_each_figure_names_the_rest(tmp_path: Path) -> None:
    built, found = shown(tmp_path, ", show=[PLC1.outputs]")
    assert built.sheets[4].show == ("PLC1.outputs",)
    check(built, found)
    first, second = figure(found, "4", "PLC1"), figure(found, "6", "PLC1")
    outputs = ["V1", "Y1", "Y2", "Y3", "Y4", "V2", "Y5", "Y6"]
    assert [t.pin for t in second.terminals] == outputs
    # The rows of sheet 4 draw the inputs and the outputs, so its figure draws them too.
    # The terminals in no group go with that first figure.
    (device,) = [d for d in built.devices if d.tag == "PLC1"]
    assert sorted(t.pin for t in first.terminals) == sorted(device.points)
    assert first.rest == () and first.note is None
    assert [(run.first, run.last) for run in second.rest] == [("C1", "X8"), ("C0", "ETH")]
    assert second.note is not None
    c1, c0 = cites_of(found, "PLC1", "C1"), cites_of(found, "PLC1", "C0")
    assert second.note.text == f"rest: C1..X8 {c1[0]}, C0..ETH {c0[0]}"
    # The rows of sheet 4 draw the outputs.
    assert on_sheet(second, "6") == []
    # The pins of the outputs are on both figures. No row of sheet 6 draws them, so the figure
    # there says nothing more, and each span on sheet 4 lists only the figure beside it.
    said = dict((pins[0], text) for pins, text in box_references(found.page("4"), "PLC1"))
    assert len(cites_of(found, "PLC1", "V1")) == 2
    assert said["PLC1:V1"] == cites_of(found, "PLC1", "V1")[0]
    assert said["PLC1:X1"] == cites_of(found, "PLC1", "X1")[0]
    assert len(cites_of(found, "PLC1", "X1")) == 1


def split(groups: int) -> str:
    """Return a drawing of a block K1 with *groups* groups, each on a sheet of its own.

    Group n has a common Vn and two outputs, An and Bn. The sheets start at sheet 2.
    """
    numbers = range(1, groups + 1)
    text = "from ferrule import *\nfrom ferrule.device import Device\n"
    text += "from ferrule.hardware.generic import *\nfrom ferrule.parts import Group, Through\n"
    text += 'class Card(Device):\n    drawn_as = "block"\n'
    for n in numbers:
        text += f'    a{n} = Through("V{n}", "A{n}")\n    b{n} = Through("V{n}", "B{n}")\n'
        text += f'    g{n} = Group("a{n}", "b{n}", common="V{n}")\n'
    text += 'P, N1 = Rail.supply("P", "N1")\nwith Location("Main"):\n    K1 = Card("K1")\n'
    for n in numbers:
        text += f'    RA{n}, RB{n} = PilotLight("RA{n}"), PilotLight("RB{n}")\n'
    for n in numbers:
        text += f'with Sheet("Group {n}"):\n    with power(P, ret=N1):\n'
        text += (
            f"        with wire(K1.a{n}): load(RA{n})\n        with wire(K1.b{n}): load(RB{n})\n"
        )
    return text


@pytest.mark.parametrize("groups", [2, 3, 9])
@pytest.mark.parametrize("preset", ["us", "iec"])
def test_the_note_names_the_sheet_of_each_run(tmp_path: Path, preset: str, groups: int) -> None:
    _, built = build_text(tmp_path, split(groups), "panel.py")
    style = PRESETS[preset]
    found = package(built, style)
    assert page_checks.figure_faults(built, found, style) == []
    assert "page-crowded" not in {f.code for f in found.findings}
    cited = {}
    for n in range(1, groups + 1):
        page = found.page(str(n + 1))
        (place,) = page.figures
        assert [t.pin for t in place.terminals] == [f"V{n}", f"A{n}", f"B{n}"]
        cited[n] = cite(spot(page.label, place.terminals[0]), style)
    for n in range(1, groups + 1):
        (place,) = found.page(str(n + 1)).figures
        others = [k for k in range(1, groups + 1) if k != n]
        assert place.note is not None
        assert place.note.text == "rest: " + ", ".join(f"V{k}..B{k} {cited[k]}" for k in others)
        lines = place.noted(style)
        assert " ".join(line.text for line in lines) == place.note.text
        assert all(line.box(style).w <= style.comment_width for line in lines)


def test_a_group_that_two_sheets_draw_is_named_on_the_first(tmp_path: Path) -> None:
    text = split(3) + "    with power(P, ret=N1), wire(K1.a2): load(RA2)\n"
    _, built = build_all(tmp_path, text)
    found = package(built, ZONES)
    first, last = figure(found, "2", "K1"), figure(found, "4", "K1")
    assert [(run.first, run.last) for run in first.rest] == [("V2", "B2"), ("V3", "B3")]
    assert [(run.first, run.last) for run in last.rest] == [("V1", "B1")]
    assert first.note is not None
    (v2, _), (v3,) = cites_of(found, "K1", "V2"), cites_of(found, "K1", "V3")
    assert first.note.text == f"rest: V2..B2 {v2}, V3..B3 {v3}"


def test_show_places_a_whole_block_on_a_sheet_whose_rows_do_not_draw_it(tmp_path: Path) -> None:
    built, found = shown(tmp_path, ", show=[PLC1]")
    check(built, found)
    # Sheet 4 draws the groups that its rows draw, and sheet 6 the whole block.
    assert [f.device for f in found.page("4").figures] == ["PLC1", "R5-8"]
    assert [f.device for f in found.page("6").figures] == ["R5-8", "PLC1"]
    place = figure(found, "6", "PLC1")
    assert place.rest == () and on_sheet(place, "6") == []
    zone = terminal_of(place, "X1").zone
    assert zone is not None and zone.text == "(4-B-7)"
    own = figure(found, "4", "PLC1")
    assert [(run.first, run.last) for run in own.rest] == [("C0", "ETH")]
    # Each box on sheet 4 names the figure on its own page. The note there names sheet 6.
    for pins, text in box_references(found.page("4"), "PLC1"):
        assert text == cites_of(found, "PLC1", pins[0].partition(":")[2])[0]
        assert text.startswith("(4-")


# Two sheets read input X1. One box of the PLC on sheet 1 draws X1 to X3, and sheet 2 draws X1 alone.
INPUT_TWICE = """from ferrule import *
from ferrule.hardware.automationdirect import C0_10DD2E_D
from ferrule.hardware.generic import *

P, N = Rail.supply("24vdc", "0vdc")
with Location("Panel"):
    PLC1 = C0_10DD2E_D("PLC1", "PLC").spare()
    LS1 = LimitSwitch("LS1", "Guard closed")
    LS2 = LimitSwitch("LS2", "Belt running")
    LS3 = LimitSwitch("LS3", "Oil level")
    LS4 = LimitSwitch("LS4", "Guard closed, rear")
with Sheet("Front"):
    with power(P):
        with wire(LS1): sense(PLC1.x[1])
        with wire(LS2): sense(PLC1.x[2])
        with wire(LS3): sense(PLC1.x[3])
with Sheet("Rear"):
    with power(P):
        with wire(LS4): sense(PLC1.x[1])
"""


def test_a_box_of_several_inputs_names_each_page_that_draws_one_of_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = build_text(tmp_path, INPUT_TWICE, "panel.py")[1]
    found = package(built, ZONES)
    assert page_checks.package_faults(built, found, ZONES) == []
    front, rear = (page.label for page in found.pages)
    # X1 leads to the other sheet from both boxes. X2 and X3 are on no other sheet.
    x1 = cites_of(found, "PLC1", "X1")
    assert len(x1) == 2
    boxes = {label: box_references(found.page(label), "PLC1") for label in (front, rear)}
    assert [(len(pins), text) for pins, text in boxes[front]] == [(3, " ".join(x1))]
    assert [(len(pins), text) for pins, text in boxes[rear]] == [(1, " ".join(x1))]
    # The room for the second reference takes a second pass.
    monkeypatch.setattr(ferrule.grid.page, "_PASSES", 1)
    assert "pages-not-settled" in {f.code for f in package(built, ZONES).findings}


def record_shown(tmp_path: Path, show: str) -> ferrule.RecordedProject:
    text = tumbler_with_one_plc_sheet()
    path = tmp_path / "tumbler.py"
    path.write_text(text.replace(SHOWN.format(show=""), SHOWN.format(show=show)), encoding="utf-8")
    return ferrule.record(path)


def test_a_group_listed_twice_in_one_show_is_reported(tmp_path: Path) -> None:
    project = record_shown(tmp_path, ", show=[PLC1.outputs, PLC1.outputs]")
    (finding,) = project.findings
    assert (finding.code, finding.message, finding.hint) == (
        "show-item",
        "PLC1.outputs is listed twice",
        "list PLC1.outputs once",
    )
    assert ferrule.build(project).sheets[4].show == ("PLC1.outputs",)


def test_a_group_shown_on_two_sheets_is_reported(tmp_path: Path) -> None:
    text = tumbler_with_one_plc_sheet()
    text = text.replace(SHOWN.format(show=""), SHOWN.format(show=", show=[PLC1.outputs]"))
    text = text.replace('with Sheet("PLC"):', 'with Sheet("PLC", show=[PLC1.outputs]):')
    path = tmp_path / "tumbler.py"
    path.write_text(text, encoding="utf-8")
    (finding,) = ferrule.record(path).findings
    assert (finding.code, finding.frames[0].label, finding.hint) == (
        "show-item",
        "PLC1.outputs is shown twice",
        "list PLC1.outputs in the show= of one sheet",
    )


GROUPED = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Group, Through

class Card(Device):
    a = Through("V", "A")
    b = Through("V", "B")
    outs = Group("a", "b", common="V")

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    K1 = Card("K1").pin("V", P)
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("One", show=[K1.outs]):
    with power(P, ret=N1):
        with wire(K1.a): load(R1)
        with wire(K1.b): load(R2)
"""


def test_show_rejects_a_group_of_a_device_that_is_not_a_block(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(GROUPED, encoding="utf-8")
    (finding,) = ferrule.record(path).findings
    assert (finding.code, finding.where.line, finding.frames[0].label) == (
        "show-item",
        16,
        "not a strip, a cable or a device",
    )
    assert finding.hint == "list only strips, cables, devices and the groups of a block in show="


# The names that the drawing binds are not the tags.
SHOWS = """\
from ferrule import *
from ferrule.hardware.automationdirect import RS4N_DE
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    lamp = PilotLight("H1")
    pump = ControlRelay("CR1").spare("contact")
    module = RS4N_DE("K1-4").pin("5", P).pin("1", N1).spare("coil[2..4]", "ch[1..4]")
    both = [module, module]
with Sheet("One", show=[{one}]):
    with power(P, ret=N1): load(lamp); load(pump)
with Sheet("Two", show={two}): ...
"""


@pytest.mark.parametrize(
    ("one", "two", "marked", "label", "hint"),
    [
        ("module, module", "[]", (11, "module"), "K1-4 is listed twice", "list module once"),
        ("", "both", (13, "both"), "K1-4 is listed twice", "list module once"),
        (
            "module",
            "[module]",
            (13, "module"),
            "K1-4 is shown twice",
            "list module in the show= of one sheet",
        ),
    ],
    ids=["twice in one", "twice in a name", "on two sheets"],
)
def test_a_show_finding_marks_the_item_as_the_drawing_writes_it(
    tmp_path: Path, one: str, two: str, marked: tuple[int, str], label: str, hint: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(SHOWS.format(one=one, two=two), encoding="utf-8")
    (finding,) = ferrule.record(path).findings
    line, text = marked
    source = path.read_text(encoding="utf-8").splitlines()[line - 1]
    frame = finding.frames[0]
    assert (finding.code, frame.label) == ("show-item", label)
    # The last place on the line that has the text is the item with the mistake.
    assert (frame.where.line, frame.where.col) == (line, source.rindex(text) + 1)
    assert finding.hint == hint


FOUR = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load, Pin

class Meter(Device):
    drawn_as = "block"
    north = "A1 A2"
    south = "PE"
    west = "S1 S2"
    east = "S3"
    power = Load("A1", Return("A2"), default=True)
    earth = Earth("PE")
    s1 = Pin("S1")
    s2 = Pin("S2")
    s3 = Pin("S3")

P, N1 = Rail.supply("P", "N1")
PE = Rail.earth("PE")
with Location("Main"):
    M1 = Meter("M1").pin(Earth, PE).spare("S1", "S2", "S3")
with Sheet("One"{show}):
    {rows}
"""
ROWS = "with power(P, ret=N1): load(M1)"


def test_a_type_can_put_terminals_on_all_four_faces(tmp_path: Path) -> None:
    built = build_text(tmp_path, FOUR.format(show="", rows=ROWS), "panel.py")[1]
    found = package(built, ZONES)
    check(built, found)
    place = figure(found, "2", "M1")
    assert {t.pin: t.side for t in place.terminals} == {
        "A1": "north",
        "A2": "north",
        "PE": "south",
        "S1": "west",
        "S2": "west",
        "S3": "east",
    }
    box = place.box
    at = {t.pin: t for t in place.terminals}
    assert at["A1"].y == at["A2"].y == pytest.approx(box.y + STYLE.figure_terminal)
    assert at["A1"].x < at["A2"].x
    assert at["PE"].y == pytest.approx(box.y + box.h - STYLE.figure_terminal)
    assert at["PE"].earth
    # A stub leaves through the terminal's own face.
    assert at["A1"].end()[1] < box.y and at["PE"].end()[1] > box.y + box.h
    assert at["A1"].zone is not None and at["A1"].zone.text == "(2-B-7)"
    # The sheet draws the figure inside the frame, and the row's box names it.
    assert figure_lines(found.page("2"), "M1", "power") == [True]


def test_each_page_that_draws_a_group_of_a_block_draws_a_figure_of_it(tmp_path: Path) -> None:
    built = build_text(tmp_path, TWO_SHEETS, "panel.py")[1]
    found = package(built, ZONES)
    check(built, found)
    one, two = figure(found, "2", "K1"), figure(found, "3", "K1")
    # Sheet 2 draws a part of the group outs. Sheet 3 draws parts of both groups.
    assert [t.pin for t in one.terminals] == ["V", "A", "B"]
    assert [t.pin for t in two.terminals] == ["V", "A", "B", "W", "C"]
    assert on_sheet(one, "2") == ["V", "A"]
    assert on_sheet(two, "3") == ["V", "B", "W", "C"]
    assert one.note is not None and two.note is None
    assert one.note.text == f"rest: W..C {cites_of(found, 'K1', 'W')[0]}"
    # Both figures draw V. The box on sheet 2 is A and the one on sheet 3 is B, so each names
    # only the figure on its own page, which says where the other one is.
    for label, own in zip(("2", "3"), cites_of(found, "K1", "V"), strict=True):
        assert [text for _, text in box_references(found.page(label), "K1")] == [own]
    # No text stands on another.
    assert found.findings == ()
    # Rows on both sheets draw V, so the zone at V on each figure names a row on its own page.
    # Only sheet 2 draws A, so the zone at A on sheet 3 names that row.
    for place, label in ((one, "2"), (two, "3")):
        zone = terminal_of(place, "V").zone
        assert zone is not None and zone.text.startswith(f"({label}-"), zone
    a_two, a_three = terminal_of(one, "A").zone, terminal_of(two, "A").zone
    assert a_two is not None and a_three is not None
    assert a_three.text == a_two.text and a_two.text.startswith("(2-")


@pytest.mark.parametrize("flow", [LEVEL, UPRIGHT], ids=["level", "upright"])
def test_a_group_that_runs_over_pages_has_a_figure_on_each(tmp_path: Path, flow: Flow) -> None:
    built = build_text(tmp_path, card(18), "panel.py")[1]
    found = package(built, directed(ZONES, flow))
    check(built, found)
    # Sheet 2 runs onto page 2.1, and the rows of both pages draw the group outs.
    assert {page.label: [f.device for f in page.figures] for page in found.pages} == {
        "2": ["K1"],
        "2.1": ["K1"],
        "3": ["K1"],
    }
    # No part of K1 is on two pages, so each box names only the figure on its own page.
    for page in found.pages:
        texts = [text for _, text in box_references(page, "K1")]
        assert texts
        assert {word.strip("()").split("-")[0] for word in " ".join(texts).split()} == {page.label}


def test_the_room_for_a_reference_counts_the_figures_of_its_pins(tmp_path: Path) -> None:
    built = build_text(tmp_path, TWO_SHEETS, "panel.py")[1]
    grids = [composed(built, sheet, ZONES) for sheet in built.sheets]

    def stand_ins(figured: dict[PinId, frozenset[str]]) -> list[int]:
        held = room(built, grids, ["1", "2", "3"], ZONES, figured)
        return [
            len(page_checks.cites(entry.text))
            for entry, _ in references(grids[0], held, ZONES)
            if entry.mark == "figure"
        ]

    assert stand_ins({}) == [1]
    # The box on sheet 2 is A, from V. Only the pages whose rows draw both of its pins count.
    v, a = PinId("K1", "V"), PinId("K1", "A")
    both, one = frozenset({"2", "3"}), frozenset({"2"})
    assert stand_ins({v: both, a: one}) == [1]
    assert stand_ins({v: both}) == [1]
    assert stand_ins({v: both, a: both}) == [2]


def test_a_block_that_no_row_uses_has_a_figure_only_where_show_lists_it(tmp_path: Path) -> None:
    # `.spare()` with no argument leaves every pin of the device open on purpose.
    declared = FOUR.replace('.pin(Earth, PE).spare("S1", "S2", "S3")', ".spare()")
    rows = "..."
    built = build_text(tmp_path, declared.format(show="", rows=rows), "panel.py")[1]
    found = package(built, ZONES)
    assert [f.device for page in found.pages for f in page.figures] == []
    built = build_text(tmp_path, declared.format(show=", show=[M1]", rows=rows), "panel.py")[1]
    found = package(built, ZONES)
    check(built, found)
    place = figure(found, "2", "M1")
    assert [t.point for t in place.terminals] == [None] * 6
    assert [t.zone for t in place.terminals] == [None] * 6
    assert [beside(place, pin) for pin in ("S1", "S2", "S3")] == [["spare"]] * 3


SIDES = """\
from ferrule import *
from ferrule.device import Device
from ferrule.parts import Faces, Load, Pin

class Meter(Device):
    {body}
    power = Load("A1", Return("A2"))
    s1 = Pin("S1")

with Location("Main"):
    M1 = Meter("M1")
"""


@pytest.mark.parametrize(
    ("body", "said"),
    [
        (
            'drawn_as = "block"\n    west = "A1 A2"',
            "S1 is in no list. Hint: put each terminal in one of the class attributes north, south, east and west.",
        ),
        (
            'drawn_as = "block"\n    west = "A1 A2 S1"\n    east = "S1"',
            "S1 is listed twice. Hint: put each terminal in one of the class attributes north, south, east and west.",
        ),
        (
            'drawn_as = "block"\n    west = "A1 A2 S1 S9"',
            "the side lists name S9, and the type has no such terminal. "
            "Hint: use its terminals: A1, A2, S1.",
        ),
        (
            'west = "A1 A2 S1"',
            "only a device drawn as a block has side lists. "
            'Hint: write drawn_as = "block", or remove the lists.',
        ),
        (
            'drawn_as = "block"\n    west = ("A1", "A2", "S1")',
            "west is tuple. Hint: write the terminals of a face as one string, with a space "
            'between the names, such as west = "1 2 3".',
        ),
        (
            'drawn_as = "block"\n    def sides(self):\n        return {"west": "A1 A2 S1"}',
            "sides() returns dict. "
            'Hint: return a Faces, such as Faces(west="1 2 3", east="4 5 6").',
        ),
        (
            'drawn_as = "block"\n    def sides(self):\n        return Faces(west="A1 A2")',
            "S1 is in no list. Hint: put each terminal on one face of the Faces that sides() "
            'returns, such as Faces(west="1 2 3").',
        ),
    ],
    ids=[
        "missing",
        "twice",
        "unknown",
        "not a block",
        "not a string",
        "not a Faces",
        "missing from sides()",
    ],
)
def test_a_type_whose_side_lists_do_not_hold_each_terminal_once_is_a_finding(
    tmp_path: Path, body: str, said: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(SIDES.format(body=body), encoding="utf-8")
    assert class_mistake(ferrule.record(path)) == said


SHIPPED = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import *

with Location("Main"):
    VFD1 = Drive("VFD1")
    SS1 = SoftStarter("SS1")
    PM1 = MonitoringRelay("PM1")
    SR1 = SafetyRelay("SR1")
    SSR1 = SolidStateRelay("SSR1")
    PWS1 = PSR_24_120_3("PWS1")
    HMI1 = HMI("HMI1")
    R5 = RS4N_DE("R5")
    PLC1 = C0_10DD2E_D("PLC1")
    AI2 = C0_04THM("AI2", cpu=PLC1)
    AI1 = C0_04AD_1("AI1", cpu=PLC1)
    DI1 = C0_16ND3("DI1", cpu=PLC1)
    DO1 = C0_16TD2("DO1", cpu=PLC1)
"""


def test_every_terminal_of_a_shipped_block_is_in_one_side_list_or_the_type_has_none(
    tmp_path: Path,
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(SHIPPED, encoding="utf-8")
    project = ferrule.record(path)
    recorded = {rec.type for rec in project.devices}
    for module in (generic, automationdirect):
        for kind in vars(module).values():
            if isinstance(kind, type) and issubclass(kind, Device) and kind.drawn_as == "block":
                # A part class of a generic type, such as RS4N_DE, covers its generic type.
                covered = {kind.__name__} | {sub.__name__ for sub in kind.__subclasses__()}
                assert covered & recorded, f"declare {kind.__name__} in SHIPPED"
    for rec in project.devices:
        listed = [pin for pins in rec.sides.values() for pin in pins]
        assert listed == [] or sorted(listed) == sorted(rec.pins), rec.tag
    # The catalog states the faces of these, and draws the rest down one face. The relays
    # that R5 mounts borrow its tag and have no figure.
    assert {rec.tag: sorted(rec.sides) for rec in project.devices if rec.tagged} == {
        "VFD1": ["east", "west"],
        "SS1": ["east", "west"],
        "PM1": ["east", "west"],
        "SR1": ["east", "west"],
        "SSR1": ["east", "west"],
        "PWS1": ["east", "west"],
        "HMI1": [],
        "R5": ["east", "west"],
        "PLC1": ["east", "south", "west"],
        "AI2": [],
        "AI1": [],
        "DI1": [],
        "DO1": [],
    }
    # The faces of the C0-10DD2E-D, as the spec sheet's order and Sam's choice give them.
    (plc,) = [rec for rec in project.devices if rec.tag == "PLC1"]
    assert plc.sides == {
        "west": ("C1", "X1", "X2", "X3", "X4", "C2", "X5", "X6", "X7", "X8", "ETH"),
        "east": ("V1", "Y1", "Y2", "Y3", "Y4", "V2", "Y5", "Y6", "C0"),
        "south": ("24vdc", "0V", "GRD"),
    }


def test_a_figure_that_would_reach_the_title_band_starts_a_column_to_the_left(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, _ = tumbler
    # With terminals this far apart, the figure of R5-8 does not fit under the one of PLC1.
    style = replace(STYLE, pitch=replace(STYLE.pitch, figure_pitch=5))
    found = package(built, style)
    plc, relays = figure(found, "4", "PLC1"), figure(found, "4", "R5-8")
    # Each body is on the grid, so each figure is less than one unit from the place that
    # the gaps give it.
    unit = style.grid
    top = style.margin + style.zone_band + style.figure_top
    assert top - 1e-6 <= plc.ink.y < top + unit
    assert top - 1e-6 <= relays.ink.y < top + unit
    edge = plc.ink.x - style.figure_gap
    assert edge - unit < relays.ink.x + relays.ink.w <= edge + 1e-6


def test_a_jumper_on_another_point_than_its_pins_is_a_short(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    _, found = tumbler
    relays = figure(found, "4", "R5-8")
    board(found.page("4").figures)
    first, *rest = relays.jumpers
    # The link names another point than the stubs that it has its dots on.
    wrong = replace(relays, jumpers=(replace(first, point=RailId("no such point")), *rest))
    with pytest.raises(Short):
        board([wrong])
    # The link is one terminal lower, so that a dot is on the stub of a pin of another point.
    step = STYLE.figure_pitch
    low = replace(
        first,
        ends=tuple((x, y + step) for x, y in first.ends),
        dots=tuple((x, y + step) for x, y in first.dots),
        hops=tuple((x, y + step) for x, y in first.hops),
    )
    with pytest.raises(Short):
        board([replace(relays, jumpers=(low, *rest))])


def with_inputs(tmp_path: Path, sheets: list[list[tuple[str, int, int]]]) -> BuiltProject:
    """Return a panel whose first sheet has the 8 inputs of PLC1, with a sheet for each item of *sheets*.

    Each row of an item is the output of PLC1 that starts it, or "", then the
    number of its contacts, and the number of branches of the `Or` that ends it.
    """
    number, lamp = count(1), count(1)
    pages = [
        "".join(f"        with wire(S[{next(number)}]): sense(PLC1.x[{n}])\n" for n in range(1, 9))
    ]
    for rows in sheets:
        body = ""
        for output, contacts, branches in rows:
            items = [output] if output else []
            items += [f"S[{next(number)}]" for _ in range(contacts)]
            if branches:
                items.append(f"Or({', '.join(f'S[{next(number)}]' for _ in range(branches))})")
            body += f"        with wire({', '.join(items)}): load(L[{next(lamp)}])\n"
        pages.append(body)
    _, built = build_text(
        tmp_path,
        f"""\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *

P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
    PLC1 = C0_10DD2E_D("PLC1").pin({{("C1", "C2", "C0", "0V"): N, ("V1", "V2", "24vdc"): P}})
    S = {{n: LimitSwitch(f"S{{n}}", f"Door {{n}}") for n in range(1, {next(number)})}}
    L = {{n: PilotLight(f"L{{n}}", f"Lamp {{n}}") for n in range(1, {next(lamp)})}}
"""
        + "".join(
            f'with Sheet("Sheet {n}"):\n    with power(P, ret=N):\n{body}'
            for n, body in enumerate(pages, 1)
        ),
    )
    return built


def outputs(first: int, *row: int) -> list[list[tuple[str, int, int]]]:
    """Return one sheet for each output of PLC1 from *first*, with one row of the contacts and branches *row*."""
    contacts, branches = row
    return [[(f"PLC1.y[{n}]", contacts, branches)] for n in range(first, 7)]


FULL_SHEETS = {
    "stations of ten rows": (
        [[(f"PLC1.y[{n}]", 2, 0), *[("", 2, 0)] * 9] for n in range(1, 7)],
        ("iec",),
    ),
    "stations of one long row": (outputs(1, 10, 0), ("us",)),
    "three long outputs": ([[(f"PLC1.y[{n}]", 13, 0) for n in range(1, 4)]], ("us", "iec-level")),
    "an output into ten branches": ([[("PLC1.y[1]", 0, 10)], *outputs(2, 0, 0)], ("iec",)),
}
"""Sheets after the inputs of PLC1 that each fit on one page beside their own figure of PLC1."""


@pytest.mark.parametrize(
    ("name", "way"), [(name, way) for name, (_, ways) in FULL_SHEETS.items() for way in ways]
)
def test_a_page_has_room_for_its_own_figures_only(name: str, way: str, tmp_path: Path) -> None:
    """The figure of PLC1 is widest on the first sheet, because it lists the pins that no row there draws."""
    sheets, _ = FULL_SHEETS[name]
    found = package(with_inputs(tmp_path, sheets), WAYS[way])
    assert len(found.pages) == len(sheets) + 1
    assert [f.problem for f in found.findings if f.level == "error"] == []
    widths = [each.ink.w for page in found.pages for each in page.figures]
    assert len(widths) == len(found.pages) and widths[0] > max(widths[1:])
