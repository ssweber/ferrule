"""The figure of each device drawn as a block (design §5, decisions #158).

`oracle.figure_problems()` reads where the rows and the figures draw each
pin, and checks each reference between them. `oracle.figure_overlaps()`
checks that no row reaches into a figure. `test_shapes.check()` runs both on
every drawing that it lays out.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import oracle
import pytest
import test_ladder as ladder
from test_build import TUMBLER, build_text

import ferrule
import ferrule.hardware.automationdirect as automationdirect
import ferrule.hardware.generic as generic
from ferrule import fonts
from ferrule.board import Short
from ferrule.built import BuiltProject
from ferrule.device import Device
from ferrule.figures import FigurePlace, TerminalPlace, board, spot
from ferrule.ladder import draw_sheet
from ferrule.layout import Placements, layout
from ferrule.scene import Circle, Group, Rect, Text
from ferrule.style import IEC, STYLE, Style
from ferrule.xref import NOT_DRAWN, cite

PUMP = Path(__file__).parent.parent / "examples/pump/pump.py"

# These tests read references by zone, so they lay out and draw with the border of the iec preset.
ZONES = Style(border=IEC)
"""The border of the iec preset, with no look: the sizes that the layout was made for."""


@pytest.fixture(scope="module")
def tumbler() -> tuple[BuiltProject, Placements]:
    built = ferrule.build(ferrule.record(TUMBLER))
    return built, layout(built, ZONES)


def figure(placements: Placements, label: str, device: str) -> FigurePlace:
    """Return the figure of *device* on page *label*."""
    (plan,) = [plan for plan in placements.sheets if plan.label == label]
    (found,) = [f for f in plan.figures if f.device == device]
    return found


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


def figure_groups(built: BuiltProject, placements: Placements, label: str) -> dict[str, Group]:
    """Return the group of each figure that the drawing of page *label* holds, by its device."""
    (plan,) = [plan for plan in placements.sheets if plan.label == label]
    scene = draw_sheet(built, plan, ZONES)
    return {
        dict(item.data)["figure"]: item
        for item in scene.items
        if isinstance(item, Group) and item.classes == ("figure",)
    }


def check(built: BuiltProject, placements: Placements) -> None:
    """Assert what must hold of every figure of *placements*."""
    assert placements.findings == ()
    assert oracle.figure_problems(built, placements, ZONES) == []
    for plan in placements.sheets:
        scene = draw_sheet(built, plan, ZONES)
        assert oracle.figure_overlaps(scene, plan) == [], plan.label
        assert oracle.outside_frame(scene) == [], plan.label


@pytest.mark.parametrize("path", [TUMBLER, PUMP], ids=["tumbler", "pump"])
def test_the_figures_of_an_example_pass_every_check(path: Path) -> None:
    built = ferrule.build(ferrule.record(path))
    check(built, layout(built, ZONES))


def test_tumbler_draws_each_block_on_the_first_page_whose_rows_draw_it(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    built, placements = tumbler
    assert {plan.label: [f.device for f in plan.figures] for plan in placements.sheets} == {
        "2": ["PWS1"],
        "3": [],
        "4": ["PLC1", "R5-8"],
        "5": ["AI2"],
        "6": [],
        "7": ["HMI1"],
        "8": [],
        "9": [],
    }
    # Each figure draws every terminal of its device, in the order of the module.
    for plan in placements.sheets:
        for found in plan.figures:
            (device,) = [d for d in built.devices if d.tag == found.device]
            assert sorted(t.pin for t in found.terminals) == sorted(device.points)
            assert found.rest == () and found.note is None


def test_a_figure_stands_at_the_top_of_the_right_edge_with_the_next_one_under_it(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    _, placements = tumbler
    plc, relays = figure(placements, "4", "PLC1"), figure(placements, "4", "R5-8")
    inner = STYLE.margin + STYLE.zone_band
    right = STYLE.page_width - inner - STYLE.figure_edge
    # Each body is on the grid of the rows (decisions #178), so a figure stands less than
    # one unit left of the edge, and less than one unit below the place that the gaps give.
    unit = STYLE.grid
    assert right - unit < plc.ink.x + plc.ink.w <= right + 1e-6
    assert right - unit < relays.ink.x + relays.ink.w <= right + 1e-6
    top = inner + STYLE.figure_top
    assert top - 1e-6 <= plc.ink.y < top + unit
    under = plc.ink.y + plc.ink.h + STYLE.figure_gap
    assert under - 1e-6 <= relays.ink.y < under + unit


def test_every_line_and_every_terminal_of_a_figure_is_on_the_grid_of_the_rows(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    _, placements = tumbler
    assert figure(placements, "4", "PLC1").terminals
    assert figure(placements, "4", "R5-8").jumpers
    ladder.test_every_line_of_a_figure_is_a_whole_number_of_units_from_the_rails(tumbler)


def test_a_terminal_prints_its_points_name_and_the_zone_of_the_row_that_draws_it(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    _, placements = tumbler
    plc = figure(placements, "4", "PLC1")
    # A row of sheet 4 draws X1 and Y4.
    assert beside(plc, "X1") == ["1", "(4-B-7)"]
    assert beside(plc, "Y4") == ["12", "(4-J-2)"]
    # The rows draw V1 in four places. The figure names the first.
    assert beside(plc, "V1") == ["24vdc", "(4-G-2)"]
    # `.pin()` wires C1, and no row draws it.
    assert beside(plc, "C1") == ["0vdc"]
    # `.unused()` leaves X7 open.
    assert beside(plc, "X7") == ["spare"]
    # A cable lands on ETH, so it has no point and no stub. GRD ends at an earth mark.
    assert beside(plc, "ETH") == [] and terminal_of(plc, "ETH").point is None
    assert beside(plc, "GRD") == [] and terminal_of(plc, "GRD").earth
    relays = figure(placements, "4", "R5-8")
    # Sheet 4 draws the coil on 5, and sheet 6 the contact on 9 and 13.
    assert beside(relays, "5") == ["9", "(4-G-7)"]
    assert beside(relays, "13") == ["24vac-A", "(6-B-2)"]


def test_a_figure_marks_the_terminals_that_the_rows_of_its_own_page_draw(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    _, placements = tumbler
    plc = figure(placements, "4", "PLC1")
    assert [t.pin for t in plc.terminals if t.here] == [
        *("X1", "X2", "X3", "X4", "X5", "X6"),
        *("V1", "Y1", "Y2", "Y3", "Y4"),
    ]
    # Sheet 4 draws the coils of R5-8, and sheet 6 draws its contacts.
    relays = figure(placements, "4", "R5-8")
    assert [t.pin for t in relays.terminals if t.here] == ["1", "2", "3", "4", "5", "6", "7", "8"]
    supply = figure(placements, "2", "PWS1")
    assert [t.pin for t in supply.terminals if t.here] == ["L1", "L2", "L3"]


def test_the_types_side_lists_put_each_terminal_on_its_face(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    _, placements = tumbler
    supply = figure(placements, "2", "PWS1")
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
    hmi = figure(placements, "7", "HMI1")
    assert [(t.pin, t.side) for t in hmi.terminals] == [
        ("1", "west"),
        ("2", "west"),
        ("3", "west"),
        ("ETH", "west"),
    ]


def test_a_fitted_jumper_is_a_link_with_a_dot_on_each_terminal_and_a_hop_over_the_others(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    built, placements = tumbler
    relays = figure(placements, "4", "R5-8")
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


def test_the_boxes_of_a_block_in_one_column_are_one_slice_with_one_line_to_the_figure(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    built, placements = tumbler
    plan = placements.sheet(4)
    assert [(cut.device, cut.names) for cut in plan.slices] == [
        ("PLC1", tuple(f"PLC1.x[{n}]" for n in range(1, 7))),
        ("PLC1", tuple(f"PLC1.y[{n}]" for n in range(1, 5))),
    ]
    # Each slice names the first terminal of the figure's column that its first pin is in.
    assert [cut.ref.text for cut in plan.slices if cut.ref] == ["(4-A-12)", "(4-A-13)"]
    parts = {place.name: place for place in plan.parts}
    assert all(parts[name].refs == () for cut in plan.slices for name in cut.names)
    # The sheet draws each slice as one box, with the tag once above it.
    scene = draw_sheet(built, plan, ZONES)
    slices = [g for g in scene.items if isinstance(g, Group) and g.classes == ("slice",)]
    assert len(slices) == 2
    for group, cut in zip(slices, plan.slices, strict=True):
        (box,) = [item for item in group.items if isinstance(item, Rect) and item.w == cut.box.w]
        assert (box.x, box.y, box.h) == (cut.box.x, cut.box.y, cut.box.h)
        assert cut.ref is not None
        assert group_texts(group) == ["PLC1", cut.ref.text]
    tags = [
        text
        for group in scene.items
        if isinstance(group, Group) and group.classes == ("part",)
        for text in group_texts(group)
        if text == "PLC1"
    ]
    assert tags == []


def test_a_box_of_a_block_alone_in_its_column_prints_the_line_itself(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    _, placements = tumbler
    for number, name, text in (
        (2, "PWS1.input", "(2-A-13)"),
        (5, "AI2.tc[1]", "(5-A-13)"),
        (7, "HMI1.power", "(7-A-14)"),
    ):
        plan = placements.sheet(number)
        (place,) = [p for p in plan.parts if p.name == name]
        assert [(r.text, r.figure) for r in place.refs] == [(text, True)]
        assert plan.slices == ()


def test_a_part_with_the_lines_of_a_coil_or_a_contact_prints_no_line_to_its_figure(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    # The row stays as tall as it is without the figure, and sheet 4 stays on one page.
    _, placements = tumbler
    for number, name in ((4, "R5-8.coil[1]"), (6, "R5-8.ch[1]")):
        (place,) = [p for p in placements.sheet(number).parts if p.name == name]
        assert place.refs and not any(r.figure for r in place.refs)
    assert [plan.label for plan in placements.sheets] == ["2", "3", "4", "5", "6", "7", "8", "9"]


def test_a_rails_name_goes_on_with_the_zone_of_its_supply_output(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    _, placements = tumbler
    rails = {
        plan.label: [label.text for label in plan.labels if label.output is not None]
        for plan in placements.sheets
    }
    assert rails["4"] == ["PWS1 / 24vdc (2-A-14)"]
    assert rails["7"] == ["PWS1 / 24vdc (2-A-14)", "PWS1 / 0vdc (2-A-14)", "PWS1 / 0vdc (2-A-14)"]
    # T1 is no block, so the rails from its secondary print no zone.
    texts = [label.text for label in placements.sheet(6).labels if label.role == "rail"]
    assert [text for text in texts if text.startswith("T1")] == ["T1 / 24vac-A", "T1 / 24vac-B"]


TWO_SUPPLIES = """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")
PE = Rail("PE", earth=True)
with Location("Panel"):
{supplies}
    K1 = ControlRelay("K1").unused("contact")
with Sheet("Power"):
    with power(L1, L2, L3):
        load(PS1)
        load(PS2)
with Sheet("Control"):
    with power(DC_24V, ret=DC_0V):
        load(K1)
"""
PS1 = """\
    PS1 = PowerSupply("PS1", volts_in="480vac", volts_out="24vdc").pin(Earth, PE)
    DC_24V, DC_0V = PS1.pos("24vdc"), PS1.neg("0vdc")
"""
PS2 = '    PS2 = PowerSupply("PS2", volts_in="480vac", volts_out="24vdc")\n'
PS2_PINS = '    PS2.pin(Earth, PE).pin("-", DC_0V).unused("+")\n'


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
    placements = layout(built, ZONES)
    assert oracle.figure_problems(built, placements, ZONES) == []
    one, two = (figure(placements, "2", tag) for tag in ("PS1", "PS2"))

    def zone(found: FigurePlace, pin: str) -> str:
        return cite(spot("2", terminal_of(found, pin)), ZONES)

    assert zone(one, "-") != zone(two, "-")
    assert terminal_of(one, "-").point == terminal_of(two, "-").point
    rails = [label.text for label in placements.sheet(3).labels if label.output is not None]
    assert rails == [f"PS1 / 24vdc {zone(one, '+')}", f"PS1 / 0vdc {zone(one, '-')}"]


def test_the_return_pin_of_a_block_ends_at_the_points_name_with_no_terminal(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    _, placements = tumbler
    plan = placements.sheet(4)
    # Each coil of R5-8 returns to 0vdc. The figure shows the pin, so the row draws no terminal.
    assert [m.kind for m in plan.marks if m.kind in ("end", "name")] == ["name"] * 4
    names = [m for m in plan.marks if m.kind == "name"]
    for mark in names:
        (label,) = [
            lb
            for lb in plan.labels
            if lb.text == "0vdc" and lb.x == mark.x + STYLE.text_gap and abs(lb.y - mark.y) < 4
        ]
        assert label.role == "rail"


def test_the_sheet_draws_a_figure_as_one_group_with_a_line_beside_its_pages_terminals(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    built, placements = tumbler
    groups = figure_groups(built, placements, "2")
    assert list(groups) == ["PWS1"]
    group = groups["PWS1"]
    said = {"PWS1", "PSR-24-120-3", "L1", "L2", "L3", "+", "-", "PE", "24vdc", "0vdc"}
    assert said <= set(group_texts(group))
    found = figure(placements, "2", "PWS1")
    # Each terminal is a group of its own, with the pin and its point.
    pins = [item for item in group.items if isinstance(item, Group)]
    assert [item.classes for item in pins] == [("pin",)] * len(found.terminals)
    assert [dict(item.data) for item in pins] == [
        {"pin": f"PWS1:{t.pin}"} | ({"point": t.point} if t.point else {}) for t in found.terminals
    ]
    for item, terminal in zip(pins, found.terminals, strict=True):
        (circle,) = [shape for shape in item.items if isinstance(shape, Circle)]
        assert (circle.cx, circle.cy) == (terminal.x, terminal.y)
    # The oracle reads the same figure from the shapes alone.
    (plan,) = [plan for plan in placements.sheets if plan.label == "2"]
    (drawn,) = oracle.drawn_figures(draw_sheet(built, plan, ZONES), ZONES)
    assert [pin.pin for pin in drawn.pins] == [f"PWS1:{t.pin}" for t in found.terminals]
    # The second line stands inside the west face, beside L1, L2 and L3, which sheet 2 draws.
    assert [pin.pin for pin in drawn.pins if pin.here] == ["PWS1:L1", "PWS1:L2", "PWS1:L3"]
    assert "(2-E-7)" in [pin.zone for pin in drawn.pins]
    # The shapes of the figure fill no more than the room that the layout kept for it.
    x, y, w, h = drawn.box
    ink = found.ink
    assert ink.x <= x + oracle.EPS and ink.y <= y + oracle.EPS
    assert x + w <= ink.x + ink.w + oracle.EPS and y + h <= ink.y + ink.h + oracle.EPS


SHOWN = 'with Sheet("Control"{show}):'


def shown(tmp_path: Path, show: str) -> tuple[BuiltProject, Placements]:
    """Return Tumbler with *show* on its sheet "Control", built and laid out."""
    text = TUMBLER.read_text(encoding="utf-8")
    assert SHOWN.format(show="") in text
    text = text.replace(SHOWN.format(show=""), SHOWN.format(show=show))
    built = build_text(tmp_path, text, "tumbler.py")[1]
    return built, layout(built, ZONES)


def test_show_places_one_group_of_a_block_and_each_figure_names_the_rest(tmp_path: Path) -> None:
    built, placements = shown(tmp_path, ", show=[PLC1.outputs]")
    assert built.sheets[4].show == ("PLC1.outputs",)
    check(built, placements)
    first, second = figure(placements, "4", "PLC1"), figure(placements, "6", "PLC1")
    outputs = ["V1", "Y1", "Y2", "Y3", "Y4", "V2", "Y5", "Y6"]
    assert [t.pin for t in second.terminals] == outputs
    # The inputs and the port are on the west face, C0 on the east and the power on the south.
    assert [t.pin for t in first.terminals] == [
        *("C1", "X1", "X2", "X3", "X4", "C2", "X5", "X6", "X7", "X8", "ETH"),
        *("C0", "24vdc", "0V", "GRD"),
    ]
    assert [(run.first, run.last) for run in first.rest] == [("V1", "Y6")]
    assert [(run.first, run.last) for run in second.rest] == [("C1", "X8"), ("C0", "ETH")]
    assert first.note is not None and second.note is not None
    assert first.note.text.startswith("rest: V1..Y6 (6-A-")
    assert second.note.text.startswith("rest: C1..X8 (4-A-13), C0..ETH (4-")
    # The rows of sheet 4 draw the outputs, so their terminals on sheet 6 are not marked.
    assert not any(t.here for t in second.terminals)
    # The slice of the outputs on sheet 4 names the figure on sheet 6.
    cuts = {cut.names[0]: cut for cut in placements.sheet(4).slices}
    assert cuts["PLC1.y[1]"].ref is not None and cuts["PLC1.y[1]"].ref.text.startswith("(6-A-")


def test_show_places_a_whole_block_on_a_sheet_whose_rows_do_not_draw_it(tmp_path: Path) -> None:
    built, placements = shown(tmp_path, ", show=[PLC1]")
    check(built, placements)
    assert [f.device for f in placements.sheet(4).figures] == ["R5-8"]
    assert [f.device for f in placements.sheet(6).figures] == ["PLC1"]
    found = figure(placements, "6", "PLC1")
    assert found.rest == () and not any(t.here for t in found.terminals)
    zone = terminal_of(found, "X1").zone
    assert zone is not None and zone.text == "(4-B-7)"


def record_shown(tmp_path: Path, show: str) -> ferrule.RecordedProject:
    text = TUMBLER.read_text(encoding="utf-8")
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
    text = TUMBLER.read_text(encoding="utf-8")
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
from ferrule.hardware.generic import *

class Card(Device):
    a = Through("V", "A")
    b = Through("V", "B")
    outs = Group("a", "b", common="V")

P, N1 = Rail("P"), Rail("N1")
with Location("Main"):
    K1 = Card("K1").pin("V", P)
    R1 = ControlRelay("R1").unused("contact")
    R2 = ControlRelay("R2").unused("contact")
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
        14,
        "not a strip, a cable or a block",
    )
    assert finding.hint == (
        "list only strips, cables, devices drawn as blocks and their groups in show="
    )


FOUR = """\
from ferrule import *
from ferrule.hardware.generic import *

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

P, N1 = Rail("P"), Rail("N1")
PE = Rail("PE", earth=True)
with Location("Main"):
    M1 = Meter("M1").pin(Earth, PE).unused("S1", "S2", "S3")
with Sheet("One"{show}):
    {rows}
"""
ROWS = "with power(P, ret=N1): load(M1)"


def test_a_type_can_put_terminals_on_all_four_faces(tmp_path: Path) -> None:
    built = build_text(tmp_path, FOUR.format(show="", rows=ROWS), "panel.py")[1]
    placements = layout(built, ZONES)
    check(built, placements)
    found = figure(placements, "2", "M1")
    assert {t.pin: t.side for t in found.terminals} == {
        "A1": "north",
        "A2": "north",
        "PE": "south",
        "S1": "west",
        "S2": "west",
        "S3": "east",
    }
    box = found.box
    at = {t.pin: t for t in found.terminals}
    assert at["A1"].y == at["A2"].y == pytest.approx(box.y + STYLE.figure_terminal)
    assert at["A1"].x < at["A2"].x
    assert at["PE"].y == pytest.approx(box.y + box.h - STYLE.figure_terminal)
    assert at["PE"].earth
    # A stub leaves through the terminal's own face.
    assert at["A1"].end()[1] < box.y and at["PE"].end()[1] > box.y + box.h
    assert at["A1"].here and at["A1"].zone is not None and at["A1"].zone.text == "(2-B-7)"
    # The sheet draws the figure inside the frame, and the row's box names it.
    (place,) = [p for p in placements.sheet(2).parts if p.name == "M1.power"]
    assert [r.figure for r in place.refs] == [True]


def test_a_block_that_no_row_uses_has_a_figure_only_where_show_lists_it(tmp_path: Path) -> None:
    # `.unused()` with no argument leaves every pin of the device open on purpose.
    declared = FOUR.replace('.pin(Earth, PE).unused("S1", "S2", "S3")', ".unused()")
    rows = "..."
    built = build_text(tmp_path, declared.format(show="", rows=rows), "panel.py")[1]
    placements = layout(built, ZONES)
    assert [f.device for plan in placements.sheets for f in plan.figures] == []
    assert oracle.figure_problems(built, placements, ZONES) == []
    built = build_text(tmp_path, declared.format(show=", show=[M1]", rows=rows), "panel.py")[1]
    placements = layout(built, ZONES)
    check(built, placements)
    found = figure(placements, "2", "M1")
    assert [t.point for t in found.terminals] == [None] * 6
    assert [t.zone for t in found.terminals] == [None] * 6
    assert [beside(found, pin) for pin in ("S1", "S2", "S3")] == [["spare"]] * 3


SIDES = """\
from ferrule import *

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
            "Meter: S1 is in no list. Put each terminal in one of the class attributes north, south, east and west.",
        ),
        (
            'drawn_as = "block"\n    west = "A1 A2 S1"\n    east = "S1"',
            "Meter: S1 is listed twice. Put each terminal in one of the class attributes north, south, east and west.",
        ),
        (
            'drawn_as = "block"\n    west = "A1 A2 S1 S9"',
            "Meter: the side lists name S9, and the type has no such terminal. "
            "Its terminals are A1, A2, S1.",
        ),
        (
            'west = "A1 A2 S1"',
            "Meter: only a device drawn as a block has side lists. "
            'Write drawn_as = "block", or remove the lists.',
        ),
        (
            'drawn_as = "block"\n    west = ("A1", "A2", "S1")',
            "Meter: west is tuple. Write the terminals of a face as one string, with a space "
            'between the names, such as west = "1 2 3".',
        ),
        (
            'drawn_as = "block"\n    def sides(self):\n        return {"west": "A1 A2 S1"}',
            "Meter: sides() returns dict. "
            'Return a Faces, such as Faces(west="1 2 3", east="4 5 6").',
        ),
    ],
    ids=["missing", "twice", "unknown", "not a block", "not a string", "not a Faces"],
)
def test_a_type_whose_side_lists_do_not_hold_each_terminal_once_stops_the_run(
    tmp_path: Path, body: str, said: str
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(SIDES.format(body=body), encoding="utf-8")
    with pytest.raises(TypeError) as raised:
        ferrule.record(path)
    assert str(raised.value) == said


SHIPPED = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import Click

with Location("Main"):
    PWS1 = PowerSupply("PWS1")
    HMI1 = HMI("HMI1")
    R5 = RelayModule("R5", part="RS4N-DE")
    PLC1 = Click("PLC1", part="C0-10DD2E-D")
    AI2 = Click("AI2", part="C0-04THM", cpu=PLC1)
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
                assert kind.__name__ in recorded, f"declare {kind.__name__} in SHIPPED"
    for rec in project.devices:
        listed = [pin for pins in rec.sides.values() for pin in pins]
        assert listed == [] or sorted(listed) == sorted(rec.pins), rec.tag
    # The catalog states the faces of these, and draws the rest down one face.
    assert {rec.tag: sorted(rec.sides) for rec in project.devices} == {
        "PWS1": ["east", "west"],
        "HMI1": [],
        "R5": ["east", "west"],
        "PLC1": ["east", "south", "west"],
        "AI2": [],
    }
    # The faces of the C0-10DD2E-D, as the spec sheet's order and Sam's choice give them.
    (plc,) = [rec for rec in project.devices if rec.tag == "PLC1"]
    assert plc.sides == {
        "west": ("C1", "X1", "X2", "X3", "X4", "C2", "X5", "X6", "X7", "X8", "ETH"),
        "east": ("V1", "Y1", "Y2", "Y3", "Y4", "V2", "Y5", "Y6", "C0"),
        "south": ("24vdc", "0V", "GRD"),
    }


def test_a_figure_that_would_reach_the_title_band_starts_a_column_to_the_left(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    built, _ = tumbler
    # With terminals this far apart, the figure of R5-8 does not fit under the one of PLC1.
    style = replace(STYLE, pitch=replace(STYLE.pitch, figure_pitch=5))
    placements = layout(built, style)
    plc, relays = figure(placements, "4", "PLC1"), figure(placements, "4", "R5-8")
    # Each body is on the grid, so each figure is less than one unit from the place that
    # the gaps give it (decisions #178).
    unit = style.grid
    top = style.margin + style.zone_band + style.figure_top
    assert top - 1e-6 <= plc.ink.y < top + unit
    assert top - 1e-6 <= relays.ink.y < top + unit
    edge = plc.ink.x - style.figure_gap
    assert edge - unit < relays.ink.x + relays.ink.w <= edge + 1e-6
    assert oracle.figure_problems(built, placements, style) == []


LONG = "Pump running, and the tank has water, and the door is closed, and so on " * 3


def test_the_rows_of_a_page_with_figures_end_left_of_them_and_so_does_a_long_comment(
    tmp_path: Path,
) -> None:
    text = PUMP.read_text(encoding="utf-8")
    assert 'comment("Pump running")' in text
    plain = ferrule.build(ferrule.record(PUMP))
    built = build_text(tmp_path, text.replace("Pump running", LONG.strip()), "pump.py")[1]
    before, after = layout(plain, ZONES), layout(built, ZONES)
    check(built, after)
    plan = after.sheet(3)
    (comment,) = [label for label in plan.labels if label.role == "note"]
    box = fonts.text_box(comment.x, comment.y, comment.text, "note", comment.anchor)
    left = min(found.ink.x for found in plan.figures)
    assert box.x + box.w <= left - STYLE.figure_gap + 1e-6
    # The long comment moves the row's end left. The short one leaves it where it was.
    ends = [max(p.x for p in page.sheet(3).parts) for page in (before, after)]
    assert ends[1] < ends[0]


def test_a_zone_reads_not_drawn_for_a_pin_whose_row_the_layout_set_aside(
    tumbler: tuple[BuiltProject, Placements], monkeypatch: pytest.MonkeyPatch
) -> None:
    from test_xref import stop_part

    built, _ = tumbler
    stop_part(monkeypatch, "PWS1", "input")
    placements = layout(built, ZONES)
    assert [found.code for found in placements.findings] == ["block-not-drawn"]
    found = figure(placements, "2", "PWS1")
    assert {t.zone.text for t in found.terminals if t.zone is not None} == {NOT_DRAWN}
    assert oracle.figure_problems(built, placements, ZONES) == []


CARD = """\
from ferrule import *
from ferrule.hardware.generic import *

class Card(Device):
    drawn_as = "block"
    a = Through("V1", "A")
    b = Through("V2", "B")
    first = Group("a", common="V1")
    second = Group("b", common="V2")

P, N1 = Rail("P"), Rail("N1")
with Location("Main"):
    K1 = Card("K1").pin(("V1", "V2"), P)
    R1 = ControlRelay("R1").unused("contact")
    R2 = ControlRelay("R2").unused("contact")
with Sheet("One"):
    with power(P, ret=N1):
        with wire(K1.a): load(R1)
        with wire(K1.b): load(R2)
with Sheet("Two"{show}):
    ...
"""


def test_a_slice_joins_only_the_boxes_whose_pins_one_figure_draws(tmp_path: Path) -> None:
    built = build_text(tmp_path, CARD.format(show=""), "panel.py")[1]
    placements = layout(built, ZONES)
    check(built, placements)
    (cut,) = placements.sheet(2).slices
    assert cut.names == ("K1.a", "K1.b")
    # With the second group on sheet 3, each box prints the line to its own figure.
    built = build_text(tmp_path, CARD.format(show=", show=[K1.second]"), "panel.py")[1]
    placements = layout(built, ZONES)
    check(built, placements)
    plan = placements.sheet(2)
    assert plan.slices == ()
    refs = {p.name: [r.text[:3] for r in p.refs] for p in plan.parts if p.name.startswith("K1")}
    assert refs == {"K1.a": ["(2-"], "K1.b": ["(3-"]}


def tampered(placements: Placements, label: str, old: FigurePlace, new: FigurePlace) -> Placements:
    """Return *placements* with the figure *new* in place of *old* on page *label*."""
    sheets = tuple(
        replace(plan, figures=tuple(new if f is old else f for f in plan.figures))
        if plan.label == label
        else plan
        for plan in placements.sheets
    )
    return replace(placements, sheets=sheets)


def test_a_jumper_on_another_point_than_its_pins_is_a_short(
    tumbler: tuple[BuiltProject, Placements],
) -> None:
    built, placements = tumbler
    relays = figure(placements, "4", "R5-8")
    board(placements.sheet(4).figures)
    first, *rest = relays.jumpers
    # The link names another point than the stubs that it has its dots on.
    wrong = replace(relays, jumpers=(replace(first, point="no such point"), *rest))
    with pytest.raises(Short):
        board([wrong])
    problems = oracle.figure_problems(built, tampered(placements, "4", relays, wrong), ZONES)
    assert any("is on no such point and has a dot on R5-8:" in p for p in problems), problems
    # The link is one terminal lower, so that a dot is on the stub of a pin of another point.
    step = STYLE.figure_pitch
    low = replace(
        first,
        ends=tuple((x, y + step) for x, y in first.ends),
        dots=tuple((x, y + step) for x, y in first.dots),
        hops=tuple((x, y + step) for x, y in first.hops),
    )
    moved = replace(relays, jumpers=(low, *rest))
    with pytest.raises(Short):
        board([moved])
    assert oracle.figure_problems(built, tampered(placements, "4", relays, moved), ZONES) != []
