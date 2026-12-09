"""The ladder sheet: its scene, its SVG and its zone references.

The small drawing below has a fuse with a rating, a branch, an `Or`, an NC
contact, terminals of a strip, and loads that return to the right rail. The
power drawing has a breaker and an overload with their ratings. The Tumbler
cases render every sheet of the answer key.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import pytest
from pinned_shapes import PINNED
from test_build import TUMBLER, build_text
from test_resolve import reverse, shuffle

import ferrule
import ferrule.layout as layout_module
from ferrule import symbols
from ferrule.built import BuiltProject
from ferrule.fonts import text_box, text_width
from ferrule.ladder import draw_sheet, ladder_sheet
from ferrule.layout import Placements, SheetPlan, layout, reference, zone
from ferrule.scene import (
    Arc,
    Box,
    Circle,
    Group,
    Line,
    Polygon,
    Polyline,
    Rect,
    Scene,
    Text,
    refs,
)
from ferrule.style import STYLE, Pen, Style, SymbolSizes, Type
from ferrule.svg import svg
from ferrule.symbols import NAMES
from ferrule.wirelist import wire_list

SVG = "{http://www.w3.org/2000/svg}"

SMALL = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, Fuse, Horn, LimitSwitch, TempSwitch

Project("Small")
L1, N = Rail("L1"), Rail("N")
MAIN = Location("Main")
with MAIN:
    FU1 = Fuse("FU1", amps=2)
    LS1 = LimitSwitch("LS1", "Door")
    LS2 = LimitSwitch("LS2")
    TS1 = TempSwitch("TS1")
    CR1 = ControlRelay("CR1")
    AS1 = Horn("AS1")
    TB1 = Strip("TB1", [Terminals(2)])

with Sheet("Control"):
    with power(L1, ret=N):
        with wire(FU1("1")):
            with wire(TB1[1], Or(LS1("2"), LS2), ~TS1("3")):   load(CR1.coil)
            with wire(CR1.contact("4"), TB1[2]):               load(AS1)
"""

PARTS = {
    "FU1.path",
    "LS1.contact",
    "LS2.contact",
    "TS1.contact",
    "CR1.coil",
    "CR1.contact",
    "AS1.horn",
}
TERMINALS = {"TB1:1", "TB1:2"}

# An `Or` of three branches, each with a contact of its own.
THREE = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, LimitSwitch

Project("Three")
L1, N = Rail("L1"), Rail("N")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    CR1 = ControlRelay("CR1")

with Sheet("Control"):
    with power(L1, ret=N):
        with wire(LS4("1"), Or(LS1, LS2, LS3), CR1.contact("2")):   load(CR1.coil)
"""

POWER = """\
from ferrule import *
from ferrule.hardware.generic import Breaker, Contactor, Motor, Overload

Project("Power")
L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3, amps=15)
    OL1 = Overload("OL1", amps=(2.5, 4)).unused("95", "96", "97", "98")
    C1 = Contactor("C1", fitted=[OL1]).unused("A1", "A2")
    MTR1 = Motor("MTR1")

with Sheet("Power"):
    with power(L1, L2, L3):
        with wire(CB1, C1, OL1):   load(MTR1)
"""


@pytest.fixture
def small(tmp_path: Path) -> BuiltProject:
    return build_text(tmp_path, SMALL, "small.py")[1]


def groups(scene: Scene | Group) -> list[Group]:
    """Return every group in *scene*, groups inside groups included."""
    found = []
    for item in scene.items:
        if isinstance(item, Group):
            found.append(item)
            found += groups(item)
    return found


def by_ref(scene: Scene, kind: str) -> dict[str, Group]:
    """Return each group whose data names a *kind*, such as "part", by that name."""
    found: dict[str, Group] = {}
    for group in groups(scene):
        for key, value in group.data:
            if key == kind:
                assert value not in found, value
                found[value] = group
    return found


def sheet_wires(built: BuiltProject, number: int) -> set[str]:
    """Return the id of each wire that a row on sheet *number* asks for."""
    return {w.id for w in built.wires if w.sheet == number}


def text_in(group: Group) -> list[str]:
    return [t.text for t in group.items if isinstance(t, Text)]


def all_text(group: Group) -> list[str]:
    """Return the text in *group* and in the groups inside it."""
    return text_in(group) + [t for g in groups(group) for t in text_in(g)]


def test_each_part_terminal_wire_and_point_of_a_small_sheet_has_one_group(
    small: BuiltProject,
) -> None:
    number = small.sheets[0].number
    scene = ladder_sheet(small, number)
    parts = by_ref(scene, "part")
    assert set(parts) == PARTS
    assert {g.classes for g in parts.values()} == {("part",)}
    devices = {dict(g.data)["device"] for g in parts.values()}
    assert devices == {"FU1", "LS1", "LS2", "TS1", "CR1", "AS1"}
    terminals = by_ref(scene, "terminal")
    assert set(terminals) == TERMINALS
    assert {g.classes for g in terminals.values()} == {("terminal",)}
    wires = by_ref(scene, "wire")
    assert set(wires) == sheet_wires(small, number)
    assert {g.classes for g in wires.values()} == {("wire",)}
    points = by_ref(scene, "point")
    assert set(points) >= {w.point for w in small.wires if w.sheet == number}
    assert {g.classes for g in points.values()} == {("point",)}


def test_a_wire_group_sits_inside_the_group_of_its_point(small: BuiltProject) -> None:
    scene = ladder_sheet(small, small.sheets[0].number)
    point_of = {w.id: w.point for w in small.wires}
    for point, group in by_ref(scene, "point").items():
        for wire in groups(group):
            assert wire.classes == ("wire",)
            assert point_of[dict(wire.data)["wire"]] == point


def test_a_group_with_no_data_carries_no_kind_class(small: BuiltProject) -> None:
    scene = ladder_sheet(small, small.sheets[0].number)
    for group in groups(scene):
        if not group.data:
            assert set(group.classes) <= {"border", "notes"}, group.classes


def test_every_wire_has_an_id_that_no_other_wire_has(small: BuiltProject) -> None:
    ids = [w.id for w in small.wires]
    assert all(ids)
    assert len(ids) == len(set(ids))
    fuse = next(w for w in small.wires if w.end == "FU1:1L1")
    assert fuse.id == "L1>FU1:1L1"


def test_wire_ids_and_places_do_not_change_when_the_rows_and_declarations_are_reordered() -> None:
    wires = ferrule.build(ferrule.record(TUMBLER)).wires
    forward = {w.id: (w.file, w.line) for w in wires}
    assert len(forward) == len(wires)
    for other in (reverse(ferrule.record(TUMBLER)), shuffle(ferrule.record(TUMBLER), 3)):
        assert {w.id: (w.file, w.line) for w in ferrule.build(other).wires} == forward


def test_a_wire_that_a_row_and_a_declaration_ask_for_keeps_the_row_sheet() -> None:
    built = ferrule.build(ferrule.record(TUMBLER))
    # A `.pin()` earlier in the file asks for each of these wires too.
    expected = {
        "PWS1:+>24vdc": 4,
        "24vdc>PLC1:V1": 4,
        "T1:X1-1>24vac-A": 6,
        "24vac-A>R5-8:15": 6,
        "PWS1:->0vdc": 7,
    }
    sheets = {w.id: w.sheet for w in built.wires}
    assert {wire: sheets[wire] for wire in expected} == expected
    rows = {f"{row[1]}>{row[2]}": row[3] for row in wire_list(built)}
    assert {wire: rows[wire] for wire in expected} == {k: str(v) for k, v in expected.items()}


def test_each_pin_that_a_row_lands_on_names_its_wire(small: BuiltProject) -> None:
    named: set[str] = set()

    def walk(item: object) -> None:
        for name in ("sources", "items", "body", "places"):
            for child in getattr(item, name, ()):
                walk(child)
        for name in ("ret", "item"):
            if getattr(item, name, None) is not None:
                walk(getattr(item, name))
        for line in getattr(item, "pins", ()):
            named.update(pin.wire for pin in line if pin.wire)
        for line in getattr(item, "joins", ()):
            named.update(w for w in line if w)

    for block in small.sheets[0].blocks:
        walk(block)
    assert named == {w.id for w in small.wires}


def test_the_line_after_an_or_of_three_branches_is_in_the_group_of_its_wire(
    tmp_path: Path,
) -> None:
    built = build_text(tmp_path, THREE, "three.py")[1]
    scene = ladder_sheet(built, built.sheets[0].number)
    wires = by_ref(scene, "wire")
    assert set(wires) == {w.id for w in built.wires}
    # The wire that leaves the `Or` lands on CR1.contact and runs from the first branch's end. The
    # ids name the ends as the row draws them, although the chain moves where the wires start.
    leaves = next(w for w in built.wires if w.end == "CR1:1")
    assert leaves.id == "LS1:2>CR1:1"
    joins = {w.id for w in built.wires if w.id.endswith(">LS1:2")}
    assert joins == {"LS2:2>LS1:2", "LS3:2>LS1:2"}
    # The line into CR1.contact ends where its symbol starts, and it is in the wire's group.
    left = next(s for s in by_ref(scene, "part")["CR1.contact"].items if isinstance(s, Line))
    ends = {s.points[-1] for s in wires[leaves.id].items if isinstance(s, Polyline)}
    assert (left.x1, left.y1) in ends
    for wire in joins:
        drawn = [s for s in wires[wire].items if isinstance(s, Polyline)]
        assert drawn, wire
        # A join stub runs right, from its branch's end to the join, below the first branch.
        assert all(s.points[0][1] == s.points[-1][1] > left.y1 for s in drawn)


OR_HEAD = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, LimitSwitch

P, Q, N1 = Rail("P"), Rail("Q"), Rail("N1")
with Location("Main"):
    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")
    LS3, LS4 = LimitSwitch("LS3"), LimitSwitch("LS4")
    R1 = ControlRelay("R1").pin(Return, N1).unused("contact")
    R2 = ControlRelay("R2").pin(Return, N1).unused("contact")
with Sheet("S"):
"""
# Each branch of an `Or` can end at a part, a point, a rail, another `Or` or an `And`.
ORS = {
    "point last": "    with power(P):\n        with wire(LS1) as X: load(R2)\n"
    "    with power(P):\n        with wire(Or(LS2, X)): load(R1)\n",
    "point first": "    with power(P):\n        with wire(LS1) as X: load(R2)\n"
    "    with power(P):\n        with wire(Or(X, LS2)): load(R1)\n",
    "rail": "    with power(P):\n        with wire(LS1): load(R2)\n"
    "    with power(Q):\n        with wire(Or(LS2, P)): load(R1)\n",
    "nested": "    with power(P):\n        with wire(Or(LS1, And(LS2, Or(LS3, LS4)))): load(R1)\n",
    "two in series": "    with power(P):\n        with wire(Or(LS1, LS2), Or(LS3, LS4)): load(R1)\n",
    "rows in the body": "    with power(P):\n        with wire(Or(LS1, LS2)):\n"
    "            load(R1)\n            load(R2)\n",
}


def whole(built: BuiltProject) -> Placements:
    """Lay out *built*, and fail when the layout set a block aside.

    Only a bug in the layout sets a block aside (decisions #154), and the
    sheet then draws nothing of the block for a test to find wrong.
    """
    placements = layout(built)
    assert placements.findings == (), [found.concise() for found in placements.findings]
    return placements


def pieces(built: BuiltProject) -> dict[str, list[tuple[tuple[float, float], ...]]]:
    """Return the lines that the layout of every sheet places for each wire, by its id."""
    found: dict[str, list[tuple[tuple[float, float], ...]]] = {}
    for plan in whole(built).sheets:
        for place in plan.wires:
            if place.wire is not None:
                found.setdefault(place.wire, []).append(place.points)
    return found


def touches(a: tuple[tuple[float, float], ...], b: tuple[tuple[float, float], ...]) -> bool:
    """Say whether an end of one line lies on the other line. Every piece is level or upright."""

    def on(p: tuple[float, float], line: tuple[tuple[float, float], ...]) -> bool:
        return any(
            min(x1, x2) <= p[0] <= max(x1, x2) and min(y1, y2) <= p[1] <= max(y1, y2)
            for (x1, y1), (x2, y2) in zip(line, line[1:], strict=False)
        )

    return any(on(p, b) for p in (a[0], a[-1])) or any(on(p, a) for p in (b[0], b[-1]))


def one_piece(lines: list[tuple[tuple[float, float], ...]]) -> bool:
    """Say whether *lines* join into one piece."""
    reached, todo = {0}, [0]
    while todo:
        i = todo.pop()
        for j, line in enumerate(lines):
            if j not in reached and touches(lines[i], line):
                reached.add(j)
                todo.append(j)
    return len(reached) == len(lines)


@pytest.mark.parametrize("rows", ORS.values(), ids=ORS)
def test_each_wire_of_an_or_is_drawn_as_one_piece(tmp_path: Path, rows: str) -> None:
    built = build_text(tmp_path, OR_HEAD + rows, "panel.py")[1]
    drawn = pieces(built)
    # The wires to N1 come from `.pin()`, which no row draws.
    assert set(drawn) == {w.id for w in built.wires if w.sheet is not None}
    for wire, lines in drawn.items():
        assert one_piece(lines), wire


def test_the_join_wire_of_a_branch_that_ends_at_a_point_has_its_stub(tmp_path: Path) -> None:
    built = build_text(tmp_path, OR_HEAD + ORS["point last"], "panel.py")[1]
    drawn = pieces(built)
    # X is LS1:2, so the wire from X joins LS2:2, where the line leaves the Or.
    (join,) = drawn["LS1:2>LS2:2"]
    (stub, *_) = drawn["LS2:2>R1:A1"]
    assert join[0][1] > stub[0][1]


def test_the_join_wire_of_a_nested_or_runs_to_the_outer_join(tmp_path: Path) -> None:
    built = build_text(tmp_path, OR_HEAD + ORS["nested"], "panel.py")[1]
    drawn = pieces(built)
    # The inner Or ends on LS3:2, and one wire joins it to LS1:2: the inner stub and the outer one.
    inner, outer = sorted(drawn["LS3:2>LS1:2"])
    assert inner[-1] == outer[0]
    assert inner[0][1] == outer[-1][1]


def drawings() -> dict[str, str]:
    from test_bank_terminal import OR_ENDS
    from test_cables import GOOD as CABLES
    from test_strips import GOOD as STRIPS

    return {
        **{f"strips, {k}": v for k, v in STRIPS.items()},
        **{f"cables, {k}": v for k, v in CABLES.items()},
        **{f"bank terminal, {k}": v for k, v in OR_ENDS.items()},
    }


@pytest.mark.parametrize("text", drawings().values(), ids=drawings())
def test_each_wire_that_a_row_asks_for_is_drawn_in_one_piece(tmp_path: Path, text: str) -> None:
    built = build_text(tmp_path, text, "panel.py")[1]
    drawn = pieces(built)
    assert {w.id for w in built.wires if w.sheet is not None} <= set(drawn)
    for wire, lines in drawn.items():
        assert one_piece(lines), wire


def test_lines_two_and_three_of_an_or_have_pieces_of_their_own(tmp_path: Path) -> None:
    from test_cables import GOOD

    built = build_text(tmp_path, GOOD["or of three lines"], "panel.py")[1]
    drawn = pieces(built)
    for wire in ("L2>C1:3L2", "L3>C1:5L3", "L2>C2:3L2", "L3>C2:5L3"):
        assert wire in drawn, wire
        assert one_piece(drawn[wire]), wire


def test_a_part_shows_its_tag_its_pins_its_rating_and_its_description(small: BuiltProject) -> None:
    scene = ladder_sheet(small, small.sheets[0].number)
    parts = by_ref(scene, "part")
    assert text_in(parts["FU1.path"]) == ["FU1", "1L1", "2T1", "2 A"]
    assert text_in(parts["LS1.contact"]) == ["LS1", "1", "2", "Door"]
    assert text_in(by_ref(scene, "terminal")["TB1:1"]) == ["TB1-1"]
    # Under the coil, the zone of the contact that it moves (decisions #155).
    assert text_in(parts["CR1.coil"]) == ["CR1", "A1", "A2", "(2-C-3)"]


def test_a_box_centres_the_one_pin_name_of_each_line() -> None:
    built = ferrule.build(ferrule.record(TUMBLER))
    group = by_ref(ladder_sheet(built, 2), "part")["PWS1.input"]
    texts = [t for t in group.items if isinstance(t, Text) and t.role == "pin"]
    assert [(t.text, t.anchor) for t in texts] == [(n, "middle") for n in ("L1", "L2", "L3")]
    assert len({t.x for t in texts}) == 1


def test_a_breaker_and_an_overload_show_their_ratings(tmp_path: Path) -> None:
    built = build_text(tmp_path, POWER, "power.py")[1]
    parts = by_ref(ladder_sheet(built, built.sheets[0].number), "part")
    assert "15 A" in text_in(parts["CB1.poles"])
    assert "2.5..4 A" in text_in(parts["OL1.poles"])


def test_a_wire_shows_its_number_and_a_rail_shows_its_name(small: BuiltProject) -> None:
    scene = ladder_sheet(small, small.sheets[0].number)
    numbers = {t for g in by_ref(scene, "wire").values() for t in text_in(g)}
    # The wire from the L1 rail to the fuse carries the rail's name.
    assert numbers >= {"L1", "1", "2", "3", "4"}
    points = by_ref(scene, "point")
    rails = [p for p in small.points if p.origin == "rail"]
    assert {p.name for p in rails} == {"L1", "N"}
    for rail in rails:
        assert rail.name in all_text(points[rail.id])


def test_the_svg_parses_and_carries_each_group_with_its_data(small: BuiltProject) -> None:
    number = small.sheets[0].number
    text = svg(ladder_sheet(small, number))
    root = ET.fromstring(text)
    found: dict[str, set[str]] = {}
    for element in root.iter(f"{SVG}g"):
        assert "id" not in element.attrib
        for key, value in element.attrib.items():
            if key.startswith("data-"):
                found.setdefault(key, set()).add(value)
    assert found["data-part"] == PARTS
    assert found["data-terminal"] == TERMINALS
    assert found["data-wire"] == sheet_wires(small, number)
    assert (root.attrib["width"], root.attrib["height"]) == ("17in", "11in")
    assert root.attrib["viewBox"] == "0 0 1224 792"


def test_the_same_drawing_gives_the_same_svg(tmp_path: Path) -> None:
    # Two separate records and builds of one file.
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first = build_text(tmp_path / "a", SMALL, "small.py")[1]
    second = build_text(tmp_path / "b", SMALL, "small.py")[1]
    number = first.sheets[0].number
    assert svg(ladder_sheet(first, number)) == svg(ladder_sheet(second, number))


def test_a_sheet_that_does_not_exist_raises_key_error(small: BuiltProject) -> None:
    with pytest.raises(KeyError):
        ladder_sheet(small, 99)


def test_a_reference_names_the_sheet_the_zone_row_and_the_zone_column() -> None:
    m = STYLE.margin
    assert reference(8, m + 1, m + 1) == "8-A-1"
    assert reference(8, STYLE.page_width - m - 1, STYLE.page_height - m - 1) == "8-K-14"
    col_w = (STYLE.page_width - 2 * m) / 14
    row_h = (STYLE.page_height - 2 * m) / 11
    assert zone(m + col_w * 1.5, m + row_h * 4.5) == ("E", 2)
    # A point outside the frame takes the nearest zone.
    assert zone(0, 0) == ("A", 1)


def test_the_border_labels_every_zone(small: BuiltProject) -> None:
    scene = ladder_sheet(small, small.sheets[0].number)
    (border,) = [g for g in groups(scene) if g.classes == ("border",)]
    labels = text_in(border)
    for label in [*"ABCDEFGHIJK", *(str(n) for n in range(1, 15))]:
        assert labels.count(label) == 2, label
    assert "Sheet 2" in labels
    assert "Control" in labels


def test_the_svg_writer_draws_each_shape() -> None:
    scene = Scene(
        100,
        50,
        (
            Group(
                ("part",),
                (
                    Line(0, 0, 10, 0, "link"),
                    Polyline(((0, 0), (5, 5), (10, 0)), "line"),
                    Polygon(((0, 0), (5, 5), (10, 0)), "symbol", fill=True),
                    Arc(10, 10, 5, 180, 360),
                    Circle(10, 10, 2.5),
                    Rect(1, 2, 3, 4, "grid"),
                    Text(5, 5, "R&D <1>", "tag", "middle", angle=-90),
                ),
                (("device", "K1"), ("part", "K1.coil")),
                box=Box(0, 0, 20, 10),
                href="#sheet-8",
            ),
        ),
    )
    root = ET.fromstring(svg(scene))
    (link,) = root.iter(f"{SVG}a")
    assert link.attrib["href"] == "#sheet-8"
    (group,) = link
    assert group.attrib == {"class": "part", "data-device": "K1", "data-part": "K1.coil"}
    tags = [child.tag.removeprefix(SVG) for child in group]
    assert tags == ["rect", "line", "polyline", "polygon", "path", "circle", "rect", "text"]
    box, *shapes, text = list(group)
    assert (box.attrib["stroke"], box.attrib["pointer-events"]) == ("none", "all")
    roles = [shape.attrib["class"] for shape in shapes]
    assert roles == ["link", "line", "symbol fill", "symbol", "symbol", "grid"]
    assert shapes[3].attrib["d"] == "M 5 10 A 5 5 0 0 1 15 10"
    assert text.text == "R&D <1>"
    assert (text.attrib["class"], text.attrib["text-anchor"]) == ("tag", "middle")
    assert text.attrib["transform"] == "rotate(-90 5 5)"
    # No shape carries a size of its own: the one style block sizes every role.
    for element in root.iter():
        assert not {"stroke-width", "font-size", "stroke-dasharray"} & set(element.attrib)


def test_one_style_block_sizes_every_role_from_the_style() -> None:
    style = Style(
        pens={**STYLE.pens, "link": Pen(0.25, 3)},
        types={**STYLE.types, "tag": Type(9, bold=True)},
    )
    root = ET.fromstring(svg(Scene(10, 10), style))
    (block,) = root.iter(f"{SVG}style")
    rules = (block.text or "").split()
    assert ".link{stroke-width:0.25;stroke-dasharray:3}" in rules
    assert "text.tag{font-size:9px;font-weight:bold}" in rules
    assert ".line{stroke-width:0.8}" in rules
    assert len([r for r in rules if r.startswith("text.")]) == len(STYLE.types)
    assert len([r for r in rules if r.startswith(".") and "stroke" in r]) == len(STYLE.pens)


@pytest.mark.parametrize("name", sorted(NAMES | {"lmit_switch"}))
@pytest.mark.parametrize("lines", [1, 3])
def test_a_symbol_returns_its_ink_and_a_pin_where_each_line_meets_it(name: str, lines: int) -> None:
    sym = symbols.symbol(name, lines, nc=True)
    assert sym.shapes
    ys = [i * STYLE.line_gap for i in range(lines)]
    assert sym.box.y <= ys[0] and sym.box.y + sym.box.h >= ys[-1]
    for i, y in enumerate(ys):
        assert sym.pin("in", i) == symbols.Pin("in", i, 0, y, "left")
        out = sym.pin("out", i)
        if name == "motor":
            assert out is None
        else:
            assert out == symbols.Pin("out", i, sym.width, y, "right")


@pytest.mark.parametrize("name", sorted(NAMES | {"lmit_switch"}))
@pytest.mark.parametrize("lines", [1, 2, 3])
@pytest.mark.parametrize("nc", [False, True])
def test_every_pin_of_every_symbol_is_on_the_grid(name: str, lines: int, nc: bool) -> None:
    for pin in symbols.symbol(name, lines, nc).pins:
        assert whole_units(pin.x) and whole_units(pin.y), pin


def whole_units(size: float, unit: float = STYLE.grid) -> bool:
    """Say whether *size* is a whole number of grid units, but for a rounding error."""
    return abs(size / unit - round(size / unit)) < 1e-9


@pytest.mark.parametrize("name", sorted(NAMES))
@pytest.mark.parametrize("lines", [2, 3])
def test_a_pin_name_keeps_line_clear_from_the_other_lines_of_its_symbol(
    name: str, lines: int
) -> None:
    sym = symbols.symbol(name, lines)
    ys = sorted({pin.y for pin in sym.pins if pin.name != "earth"})
    for slot in sym.slots:
        if slot.role != "pin":
            continue
        box = text_box(slot.x, slot.y, "8", "pin", slot.anchor)
        for line, y in enumerate(ys):
            if line != slot.line:
                assert max(box.y - y, y - (box.y + box.h)) >= STYLE.line_clear, (slot, y)


def test_a_wire_number_keeps_line_clear_from_the_line_above_its_own() -> None:
    # The number stands `label_gap` over its line, and the next line up is `line_gap` away.
    box = text_box(0, -STYLE.label_gap, "8", "number", "middle")
    assert STYLE.line_gap + box.y >= STYLE.line_clear


def test_the_grid_is_a_tenth_of_an_inch_and_the_sizes_that_place_pins_are_whole_units() -> None:
    assert STYLE.grid == STYLE.pitch.unit == 7.2
    for size in (
        STYLE.line_gap,
        STYLE.lead,
        STYLE.branch,
        STYLE.earth_stub,
        STYLE.row_clear,
        STYLE.block_gap,
        STYLE.first_row,
        STYLE.head_margin,
    ):
        assert whole_units(size)
    for name in sorted(NAMES):
        assert whole_units(symbols.symbol(name, 3).width), name
    # Pin "earth" of a motor is under the middle of its ring, so half the width is on the grid.
    assert whole_units(symbols.symbol("motor", 3).width, 2 * STYLE.grid)


def test_a_roomier_pitch_changes_the_gaps_and_not_the_unit() -> None:
    # A density setting is another set of counts on the same unit (decisions #171).
    roomy = replace(STYLE, pitch=replace(STYLE.pitch, row_gap=2, block_gap=4))
    assert roomy.grid == STYLE.grid
    assert roomy.row_clear == 2 * STYLE.grid and roomy.block_gap == 4 * STYLE.grid
    assert roomy.line_gap == STYLE.line_gap


def test_on_grid_gives_two_sums_that_reach_one_grid_line_the_same_place() -> None:
    unit = STYLE.grid
    sums = {STYLE.on_grid(a * unit + (30 - a) * unit) for a in range(31)}
    assert sums == {30 * unit}
    assert STYLE.on_grid(100.0) == 100.0


def test_a_symbol_has_a_slot_for_its_tag_each_pin_name_and_its_description() -> None:
    contact = symbols.symbol("contact", 2)
    (tag,) = [s for s in contact.slots if s.role == "tag"]
    assert tag.y < contact.box.y
    (description,) = [s for s in contact.slots if s.role == "description"]
    assert description.y > contact.box.y + contact.box.h
    pins = {(s.pin, s.line): s for s in contact.slots if s.role == "pin"}
    assert set(pins) == {(p.name, p.line) for p in contact.pins}
    # A pin's name goes outside the symbol, under its line, anchored away from it.
    assert (pins["in", 1].x < 0, pins["in", 1].y > STYLE.line_gap) == (True, True)
    assert (pins["in", 1].anchor, pins["out", 1].anchor) == ("end", "start")
    # A box puts each pin's name inside, and has no description.
    box = symbols.symbol("plc_input")
    assert {s.role for s in box.slots} == {"tag", "pin"}
    assert all(0 < s.x < box.width for s in box.slots if s.role == "pin")
    # Each line of a box also has a slot in the middle, for a line whose pins have one name.
    middle = [s for s in box.slots if s.role == "pin" and s.pin is None]
    assert [(s.x, s.anchor) for s in middle] == [(box.width / 2, "middle")]
    # A transformer on one line is drawn as a box, but it is not a module.
    transformer = symbols.symbol("transformer")
    assert "description" in {s.role for s in transformer.slots}
    assert all(s.x < 0 or s.x > transformer.width for s in transformer.slots if s.role == "pin")
    # A terminal has one slot, above it, for its marking.
    (marking,) = symbols.symbol("terminal").slots
    assert (marking.role, marking.pin) == ("pin", None)


@pytest.mark.parametrize("name", sorted(NAMES - {"terminal"}))
def test_the_tag_and_the_description_are_centred_on_the_width(name: str) -> None:
    sym = symbols.symbol(name, 2)
    assert {s.x for s in sym.slots if s.role in ("tag", "description")} == {sym.width / 2}


def test_place_moves_the_shapes_the_pins_and_the_slots() -> None:
    sym = symbols.symbol("coil")
    moved = symbols.place(sym, 50, 100)
    assert moved.pin("in", 0) == symbols.Pin("in", 0, 50, 100, "left")
    assert (moved.box.x, moved.box.y) == (sym.box.x + 50, sym.box.y + 100)
    assert [(s.x, s.y) for s in moved.slots] == [(s.x + 50, s.y + 100) for s in sym.slots]
    circle = next(s for s in moved.shapes if isinstance(s, Circle))
    assert (circle.cx, circle.cy) == (sym.width / 2 + 50, 100)


def test_only_a_symbol_with_a_normally_closed_form_draws_one() -> None:
    for name, entry in symbols.SYMBOLS.items():
        closed = symbols.symbol(name, nc=True)
        assert (closed != symbols.symbol(name)) == entry.nc, name


def test_every_symbol_size_comes_from_the_style() -> None:
    # The width is two grid units.
    small = Style(symbols=SymbolSizes(width=14.4, plate_half_gap=2, plate_half_height=3))
    sym = symbols.symbol("contact", style=small)
    assert (sym.box.y, sym.box.h) == (-3, 6)
    assert sym.pin("out", 0) == symbols.Pin("out", 0, 14.4, 0, "right")


def test_an_actuator_mark_hangs_under_the_contact() -> None:
    k = STYLE.symbols
    contact = symbols.symbol("contact")
    for name in ("limit_switch", "temp_switch"):
        sym = symbols.symbol(name)
        assert sym.box.y + sym.box.h > k.hang, name
    # The temperature mark hangs below the contact's plates, and it is about as tall.
    temp = symbols.symbol("temp_switch")
    mark = temp.box.y + temp.box.h - (contact.box.y + contact.box.h) - k.hang
    assert contact.box.h / 2 <= mark <= contact.box.h
    assert symbols.symbol("speed_switch") == contact


def test_refs_lists_the_data_of_every_group() -> None:
    inner = Group(("wire",), (), (("wire", "a>b"),))
    scene = Scene(10, 10, (Group(("point",), (inner,), (("point", "a"),)),))
    assert refs(scene) == [("point", "a"), ("wire", "a>b")]


ODD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.parts import Contact

class Odd(Device):
    contact = Contact(no=("1", "2"), symbol="lmit_switch", default=True)

L1 = Rail("L1")
with Location("Main"):
    S1 = Odd("S1").unused("1", "2")
    S2 = Odd("S2").unused("1", "2")
"""


def test_a_symbol_that_the_set_does_not_have_is_one_warning_at_the_type(tmp_path: Path) -> None:
    built = build_text(tmp_path, ODD, "odd.py")[1]
    (found,) = [f for f in built.findings if f.code == "symbol-unknown"]
    assert found.level == "warning"
    assert found.where.line == 6
    assert 'the type Odd has symbol="lmit_switch"' in found.message


TWO_RETURNS = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import ControlRelay
from ferrule.parts import Load

class Heater(Device):
    element = Load("1", Return("2"), Return("3"), default=True)

P, N1, N2 = Rail("P"), Rail("N1"), Rail("N2")
with Location("Main"):
    H1 = Heater("H1").pin("3", N2)
    R1 = ControlRelay("R1").unused("contact")
with Sheet("S"):
    with power(P, ret=N1):
        load(H1)
        load(R1)
"""


def test_the_row_after_a_load_with_more_return_pins_than_lines_goes_below_them(
    tmp_path: Path,
) -> None:
    built = build_text(tmp_path, TWO_RETURNS, "panel.py")[1]
    plan = whole(built).sheets[0]
    # H1's second Return pin steps down below its line and ends at a terminal named N2.
    (end,) = [m for m in plan.marks if m.kind == "end"]
    (relay,) = [p for p in plan.parts if p.ref.device == "R1"]
    placed = symbols.place(symbols.symbol(relay.symbol, len(relay.ys)), relay.x, relay.ys[0])
    (tag,) = [s for s in placed.slots if s.role == "tag"]
    top = text_box(tag.x, tag.y, relay.ref.device, "tag", tag.anchor).y
    assert top >= end.y + STYLE.symbols.terminal_radius + STYLE.row_clear


def test_a_core_of_a_cable_is_drawn_as_a_core(tmp_path: Path) -> None:
    from test_cables import GOOD

    built = build_text(tmp_path, GOOD["motor"], "panel.py")[1]
    scene = ladder_sheet(built, built.sheets[0].number)
    cores = by_ref(scene, "core")
    assert set(cores) == {"CBL2:1", "CBL2:2", "CBL2:3", "CBL2:GNYE"}
    assert {g.classes for g in cores.values()} == {("core",)}
    assert {dict(g.data)["cable"] for g in cores.values()} == {"CBL2"}
    assert "terminal" not in {key for g in groups(scene) for key, _ in g.data}


@pytest.fixture(scope="module")
def tumbler() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER))


def test_every_tumbler_sheet_renders_and_parses(tumbler: BuiltProject, tmp_path: Path) -> None:
    for sheet in tumbler.sheets:
        text = svg(ladder_sheet(tumbler, sheet.number))
        (tmp_path / f"sheet-{sheet.number}.svg").write_text(text, encoding="utf-8")
        found = {
            element.attrib["data-wire"]
            for element in ET.fromstring(text).iter(f"{SVG}g")
            if "data-wire" in element.attrib
        }
        assert found >= sheet_wires(tumbler, sheet.number), sheet.number


def test_text_is_measured_in_helvetica_or_helvetica_bold_by_its_role() -> None:
    # Adobe's Helvetica: "!" is 278 wide, and 333 in the bold. The tag is bold.
    style = replace(STYLE, types={**STYLE.types, "tag": Type(10, bold=True), "pin": Type(10)})
    assert text_width("!!", "pin", style) == pytest.approx(5.56)
    assert text_width("!!", "tag", style) == pytest.approx(6.66)
    # A character that the table does not list counts as an em.
    assert text_width("→", "pin", style) == pytest.approx(10)
    box = text_box(100, 50, "!!", "pin", "end", style)
    assert (box.x + box.w, box.y < 50 < box.y + box.h) == (100, True)


def owned_texts(items: tuple, owner: tuple[str, str] | None = None) -> list:
    """Return each upright text in *items* with the part, terminal or core that it belongs to."""
    found = []
    for item in items:
        if isinstance(item, Group):
            kind = item.classes[0] if item.classes else None
            own = (kind, dict(item.data)[kind]) if kind in ("part", "terminal", "core") else owner
            found += owned_texts(item.items, own)
        elif isinstance(item, Text) and item.angle == 0:
            found.append((owner, item))
    return found


def overlaps(a: Box, b: Box) -> bool:
    return a.x < b.x + b.w and b.x < a.x + a.w and a.y < b.y + b.h and b.y < a.y + a.h


def test_tumbler_has_no_unknown_symbol(tumbler: BuiltProject) -> None:
    assert [f for f in tumbler.findings if f.code == "symbol-unknown"] == []


def level_and_upright(plan: SheetPlan) -> tuple[list, list]:
    """Return the level and the upright straight lines of *plan*'s wires, each with its piece."""
    level, upright = [], []
    for piece in plan.wires:
        for (x1, y1), (x2, y2) in pairwise(piece.points):
            if y1 == y2 and x1 != x2:
                level.append((min(x1, x2), max(x1, x2), y1, piece))
            elif x1 == x2 and y1 != y2:
                upright.append((x1, min(y1, y2), max(y1, y2), piece))
    return level, upright


DEFECT_HEAD = """\
from ferrule import *
from ferrule.hardware.generic import Breaker, ControlRelay, LimitSwitch, Motor

P, Q, N1, N2 = Rail("P"), Rail("Q"), Rail("N1"), Rail("N2")
L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")
PE = Rail("PE", earth=True)
with Location("Main"):
    LS1, LS2, LS3 = LimitSwitch("LS1"), LimitSwitch("LS2"), LimitSwitch("LS3")
    R1, R2, R3, R4 = (ControlRelay(f"R{n}").unused("contact") for n in (1, 2, 3, 4))
    CB1 = Breaker("CB1", poles=3)
    MTR1, MTR2 = Motor("MTR1").pin(Earth, PE), Motor("MTR2").pin(Earth, PE)
with Sheet("S"):
"""
# Drawings that an earlier layout drew wrong. They are in the probe set, and the test below
# runs the checks that caught each one.
DEFECTS = {
    # N2 has a right rail of its own, left of N1's.
    "a nested block with a ret= of its own": "    with power(P, ret=N1):\n"
    "        with wire(LS1) as X:\n"
    "            load(R1)\n"
    "            with power(X, ret=N2):\n"
    "                load(R2)\n"
    "            with power(X):\n"
    "                load(R3)\n"
    "        load(R4)\n",
    # The line from LS3 stops short of the branches, which start at X and Y.
    "an or whose branches all start at points": "    with power(P):\n"
    "        with wire(LS1) as X: load(R2)\n"
    "    with power(P):\n"
    "        with wire(LS2) as Y: load(R3)\n"
    "    with power(Q):\n"
    "        with wire(LS3, Or(X, Y)): load(R1)\n",
    # A line runs from LS1 to the lane that drops to R1 and R2.
    "a row whose first body item is a block": "    with power(P, ret=N1):\n"
    "        with wire(LS1) as X:\n"
    "            with power(X):\n"
    "                load(R1)\n"
    "            load(R2)\n",
    # T3 stands for three points, and the block draws a rail for each.
    "a block that starts from a name of three points": "    with power(L1, L2, L3):\n"
    "        with wire(CB1) as T3: ...\n"
    "    with power(T3):\n"
    "        load(MTR1)\n"
    "        load(MTR2)\n",
}


def probe_set() -> dict[str, Path | str]:
    """Return the drawings that the layout checks below run over, by name.

    They are Tumbler, the pump, every `Or` above, every drawing of the cable,
    strip, bank terminal and screw tests, the drawings of this file, blocks
    that start from a column of parts, and drawings that an earlier layout
    drew wrong.
    """
    from test_screws import GOOD as SCREWS

    found: dict[str, Path | str] = {
        "tumbler": TUMBLER,
        "pump": TUMBLER.parent.parent / "pump" / "pump.py",
        **{f"or, {k}": OR_HEAD + v for k, v in ORS.items()},
        **drawings(),
        **{f"screws, {k}": v for k, v in SCREWS.items()},
        **columns(),
        **named_rails(),
        **{f"defect, {k}": DEFECT_HEAD + v for k, v in DEFECTS.items()},
    }
    for name in ("SMALL", "THREE", "POWER", "ODD", "TWO_RETURNS"):
        found[name] = globals()[name]
    return found


def columns() -> dict[str, str]:
    """Return drawings whose blocks start from parts, such as terminals, screws or a thermocouple."""
    import test_cables as tc
    import test_screws as ts

    boards = tc.CABLES + tc.BOARD
    motors = 'MTR1 = Motor("MTR1").pin(Earth, PE)\nMTR2 = Motor("MTR2").pin(Earth, PE)'
    breaker = motors + '\nCB1 = Breaker("CB1", poles=3)'
    fuses = "".join(f'\nFU{n} = Fuse("FU{n}")' for n in (1, 2, 3))
    two_poles = '\nCB2 = Breaker("CB2", poles=2)'
    relays = tc.R1N + "\n" + tc.R1N.replace("R1", "R2")
    second = '\nMTR2 = Motor("MTR2").pin(Earth, PE)\nOL2 = Overload("OL2").unused("trip")'
    two_rows = "    with wire(OL1.poles): load(MTR1)\n    with wire(OL2.poles): load(MTR2)\n"
    # A terminal fed straight from a rail is drawn as a rail with the terminal's name. So the
    # terminals that start these blocks are fed through a fuse or a breaker.
    return {
        "column, terminals, two rows": tc.drawing(
            motors + fuses,
            "".join(f"with power(L{n}):\n    with wire(FU{n}): feed(TB[{n}])\n" for n in (1, 2, 3))
            + "with power(TB[1, 2, 3]):\n"
            "    with wire(CBL2[1, 2, 3]): load(MTR1)\n"
            "    with wire(CBL1[1, 2, 3]): load(MTR2)",
            boards,
        ),
        "column, terminals fed through a breaker, two rows": tc.drawing(
            breaker,
            "with power(L1, L2, L3):\n    with wire(CB1): feed(TB[1, 2, 3])\n"
            "with power(TB[1, 2, 3]):\n"
            "    with wire(CBL2[1, 2, 3]): load(MTR1)\n"
            "    with wire(CBL1[1, 2, 3]): load(MTR2)",
            boards,
        ),
        "column, a group, two rows": tc.drawing(
            breaker,
            "with power(L1, L2, L3):\n    with wire(CB1): feed((TB[1], CBL2[2], TB[3]))\n"
            "with power((TB[1], CBL2[2], TB[3])):\n    load(MTR1)\n    load(MTR2)",
            boards,
        ),
        "column, a rail between terminals": tc.drawing(
            motors + fuses,
            "with power(L2):\n    with wire(FU2): feed(TB[2])\n"
            "with power(L1, TB[2], L3): load(MTR1)",
            boards,
        ),
        "column, terminals then a rail": tc.drawing(
            motors + two_poles,
            "with power(L1, L2):\n    with wire(CB2): feed((TB[1], TB[2]))\n"
            "with power(TB[1], TB[2], L3): load(MTR1)",
            boards,
        ),
        "column, two terminals, two rows of two lines": tc.drawing(
            two_poles,
            "with power(L1, L2):\n    with wire(CB2): feed((TB[1], TB[2]))\n"
            "with power(TB[1], TB[2]):\n"
            "    with wire(CBL1[1, 2]): feed(TB[3, 4])\n"
            "    with wire(CBL1[3, 4]): feed(TB[5, 6])",
            boards,
        ),
        "column, a thermocouple, two rows": tc.drawing(
            relays + '\nTC1 = Thermocouple("TC1")',
            "with power(P):\n    load(R1)\n    load(R2)\n"
            "with power(TC1):\n    with wire(CBL1[1, 2]): feed(TB[1, 2])\n"
            "    with wire(CBL1[3, 4]): feed(TB[3, 4])",
            boards,
        ),
        "column, screws, two rows": ts.panel(
            ts.CONTACTORS + second,
            ts.COILS + "with power(X1, X2, X3): feed(C1.poles)\n"
            'with power(C1["2T1", "4T2", "6T3"]):\n' + two_rows,
        ),
        "column, screws and a terminal, two rows": ts.panel(
            ts.TB + "\n" + ts.CONTACTORS + second,
            ts.COILS + "with power(X1, X2, X3): feed(C1.poles)\n"
            "with power(X2): feed(TB[2])\n"
            'with power((C1["2T1"], TB[2], C1["6T3"])):\n' + two_rows,
        ),
        "column, screws and a terminal, one row": ts.panel(
            ts.TB + "\n" + ts.CONTACTORS,
            ts.COILS + "with power(X1, X2, X3): feed(C1.poles)\n"
            "with power(X2): feed(TB[2])\n"
            'with power((C1["2T1"], TB[2], C1["6T3"])):\n'
            "    with wire(OL1.poles): load(MTR1)\n",
        ),
    }


def named_rails() -> dict[str, str]:
    """Return drawings whose blocks start from terminals fed straight from a rail.

    Each such terminal is drawn as a rail with the terminal's name.
    """
    import test_cables as tc

    boards = tc.CABLES + tc.BOARD
    motors = 'MTR1 = Motor("MTR1").pin(Earth, PE)\nMTR2 = Motor("MTR2").pin(Earth, PE)'
    relays = tc.R1N + "\n" + tc.R1N.replace("R1", "R2")
    return {
        "rails, terminals on named rails, two rows": tc.drawing(
            motors,
            "with power(L1, L2, L3): feed(TB[1, 2, 3])\n"
            "with power(TB[1, 2, 3]):\n"
            "    with wire(CBL2[1, 2, 3]): load(MTR1)\n"
            "    with wire(CBL1[1, 2, 3]): load(MTR2)",
            boards,
        ),
        "rails, a group on named rails, two rows": tc.drawing(
            motors,
            "with power(L1, L2, L3): feed((TB[1], CBL2[2], TB[3]))\n"
            "with power((TB[1], CBL2[2], TB[3])):\n    load(MTR1)\n    load(MTR2)",
            boards,
        ),
        "rails, a terminal on a named rail between rails": tc.drawing(
            motors, "with power(L2): feed(TB[2])\nwith power(L1, TB[2], L3): load(MTR1)", boards
        ),
        "rails, terminals on named rails then a rail": tc.drawing(
            motors,
            "with power(L1, L2): feed((TB[1], TB[2]))\nwith power(TB[1], TB[2], L3): load(MTR1)",
            boards,
        ),
        "rails, two terminals on named rails, two rows": tc.drawing(
            relays,
            "with power(P): feed((TB[1], TB[2]))\nwith power(TB[1], TB[2]):\n    load(R1)\n"
            "    load(R2)",
            boards,
        ),
    }


PROBES = probe_set()


@pytest.fixture(scope="module", params=sorted(PROBES))
def probe(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> tuple[BuiltProject, Placements]:
    source = PROBES[request.param]
    if isinstance(source, Path):
        built = ferrule.build(ferrule.record(source))
    else:
        built = build_text(tmp_path_factory.mktemp("probe"), source, "panel.py")[1]
    return built, whole(built)


def sheet_texts(built: BuiltProject, plan: SheetPlan) -> list:
    """Return each text that a sheet's rows print, with its owner and the box that it covers."""
    return [
        (owner, t, text_box(t.x, t.y, t.text, t.role, t.anchor))
        for owner, t in owned_texts(draw_sheet(built, plan).items)
        if t.role not in ("zone", "caption", "title")
    ]


def test_no_text_covers_another_text_or_another_part(
    probe: tuple[BuiltProject, Placements],
) -> None:
    built, placements = probe
    for plan in placements.sheets:
        texts = sheet_texts(built, plan)
        for i, (_, a, box) in enumerate(texts):
            for _, b, other in texts[i + 1 :]:
                assert not overlaps(box, other), (plan.number, a, b)
        for owner, t, box in texts:
            for part in plan.parts:
                if (part.kind, part.name) != owner:
                    assert not overlaps(box, part.box), (plan.number, t, part.name)


def test_no_line_crosses_a_text(probe: tuple[BuiltProject, Placements]) -> None:
    built, placements = probe
    for plan in placements.sheets:
        level, upright = level_and_upright(plan)
        for _, t, b in sheet_texts(built, plan):
            for lo, hi, y, _ in level:
                assert not (b.y < y < b.y + b.h and lo < b.x + b.w and b.x < hi), (plan.number, t)
            for x, top, bottom, _ in upright:
                assert not (b.x < x < b.x + b.w and top < b.y + b.h and b.y < bottom), (
                    plan.number,
                    t,
                )


def test_every_text_keeps_a_gap_from_each_upright_line_beside_it(
    probe: tuple[BuiltProject, Placements],
) -> None:
    # A line that touches a text, or stands a hair from it, passes the test above. No text
    # labels an upright line, so each text keeps `line_clear` from every one that passes it.
    built, placements = probe
    for plan in placements.sheets:
        _, upright = level_and_upright(plan)
        for _, t, b in sheet_texts(built, plan):
            for x, top, bottom, piece in upright:
                if top < b.y + b.h and b.y < bottom:
                    gap = max(b.x - x, x - (b.x + b.w))
                    assert gap >= STYLE.line_clear - 1e-6, (plan.number, t, piece.wire, gap)


def labelled_texts(items: tuple, owner: tuple | None = None, point: str | None = None) -> list:
    """Return each upright text in *items* with its part, terminal or core and with its point.

    The first is the kind and the name of the part whose group the text is
    in, or None. The second is the id of the point whose group the text is
    in, or None.
    """
    found = []
    for item in items:
        if isinstance(item, Group):
            kind = item.classes[0] if item.classes else None
            data = dict(item.data)
            own = (kind, data[kind]) if kind in ("part", "terminal", "core") else owner
            found += labelled_texts(item.items, own, data["point"] if kind == "point" else point)
        elif isinstance(item, Text) and item.angle == 0:
            found.append((owner, point, item))
    return found


def labels_line(
    plan: SheetPlan, points: dict, owner: tuple | None, point: str | None, t: Text, piece
) -> bool:
    """Say whether the text *t* labels the line *piece*, by the rule of design §5.

    A wire number labels the line that it stands over. A text of a part,
    such as its tag, a pin's name or its description, labels each line that
    ends on a pin of the part. Any other text in the group of a point, such
    as the name of a rail, labels the lines of that point. *points* has the
    point of each wire, by the wire's id.
    """
    ends = (piece.points[0], piece.points[-1])
    if owner is not None:
        pins = {
            (pin.x, pin.y)
            for place in plan.parts
            if (place.kind, place.name) == owner
            for pin in symbols.place(
                symbols.symbol(place.symbol, len(place.ys), place.ref.nc), place.x, place.ys[0]
            ).pins
        }
        return any(end in pins for end in ends)
    if point is None:
        return False
    over = [
        p
        for p in plan.wires
        if p.number and p.at == t.x and t.role == "number" and t.anchor == "middle"
        if any(a[1] == b[1] == t.y + STYLE.label_gap for a, b in pairwise(p.points))
    ]
    if over:
        return any(piece is p for p in over)
    return point in (piece.point, points.get(piece.wire))


def test_every_text_keeps_a_gap_from_each_level_line_that_it_does_not_label(
    probe: tuple[BuiltProject, Placements],
) -> None:
    # A level line a hair above, below or beside a text passes `test_no_line_crosses_a_text`.
    built, placements = probe
    points = {w.id: w.point for w in built.wires}
    for plan in placements.sheets:
        level, _ = level_and_upright(plan)
        for owner, point, t in labelled_texts(draw_sheet(built, plan).items):
            if t.role in ("zone", "caption", "title"):
                continue
            b = text_box(t.x, t.y, t.text, t.role, t.anchor)
            for lo, hi, y, piece in level:
                beside = max(lo - (b.x + b.w), b.x - hi, 0)
                above = max(b.y - y, y - (b.y + b.h), 0)
                gap = math.hypot(beside, above)
                if gap >= STYLE.line_clear - 1e-6:
                    continue
                assert labels_line(plan, points, owner, point, t, piece), (
                    plan.number,
                    t,
                    piece.wire,
                    gap,
                )


def test_each_wire_number_stands_over_its_own_line(
    probe: tuple[BuiltProject, Placements],
) -> None:
    for plan in probe[1].sheets:
        for piece in plan.wires:
            if piece.at is None:
                continue
            assert piece.number, (plan.number, piece.wire)
            xs = [p[0] for p in piece.points]
            assert min(xs) < piece.at < max(xs), (plan.number, piece.wire, piece.at)


def strokes(plan: SheetPlan) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Return the two ends of each straight stroke of *plan*'s brackets and earth marks."""
    found = [pair for bracket in plan.brackets for pair in pairwise(bracket.points)]
    half, step = STYLE.earth_half, STYLE.earth_step
    for mark in plan.marks:
        if mark.kind == "earth":
            for i in range(3):
                y = mark.y + i * step
                found.append(((mark.x - half + i * step, y), (mark.x + half - i * step, y)))
    return found


def test_no_bracket_and_no_earth_mark_crosses_a_text_a_line_or_a_part(
    probe: tuple[BuiltProject, Placements],
) -> None:
    built, placements = probe
    for plan in placements.sheets:
        level, upright = level_and_upright(plan)
        texts = sheet_texts(built, plan)
        for (x1, y1), (x2, y2) in strokes(plan):
            at = (plan.number, (x1, y1), (x2, y2))
            box = Box(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1))
            for _, t, other in texts:
                assert not overlaps(box, other), (*at, t)
            for part in plan.parts:
                assert not overlaps(box, part.box), (*at, part.name)
            for lo, hi, y, piece in level:
                crosses = lo < x1 < hi and min(y1, y2) < y < max(y1, y2)
                along = y1 == y2 == y and min(x1, x2) < hi and lo < max(x1, x2)
                assert not crosses and not along, (*at, piece.wire)
            for x, top, bottom, piece in upright:
                crosses = top < y1 < bottom and min(x1, x2) < x < max(x1, x2)
                along = x1 == x2 == x and min(y1, y2) < bottom and top < max(y1, y2)
                assert not crosses and not along, (*at, piece.wire)


def test_a_level_line_hops_over_each_upright_line_that_it_crosses(
    probe: tuple[BuiltProject, Placements],
) -> None:
    for plan in probe[1].sheets:
        level, upright = level_and_upright(plan)
        for lo, hi, y, piece in level:
            for x, top, bottom, _ in upright:
                assert not (lo < x < hi and top < y < bottom), (plan.number, piece.wire, x, y)


def hops(plan: SheetPlan) -> list[tuple[float, float]]:
    """Return the place of each hop of a sheet: where the line would cross the other line."""
    found = []
    for piece in plan.wires:
        slanted = [(a, b) for a, b in pairwise(piece.points) if a[0] != b[0] and a[1] != b[1]]
        # `board.hop` draws a hop as six slanted stretches.
        assert len(slanted) % 6 == 0, piece
        for k in range(0, len(slanted), 6):
            (x1, y1), (x2, y2) = slanted[k][0], slanted[k + 5][1]
            found.append(((x1 + x2) / 2, (y1 + y2) / 2))
    return found


def test_no_hop_is_within_a_grid_unit_of_a_dot_a_pin_or_a_wire_number(
    probe: tuple[BuiltProject, Placements],
) -> None:
    built, placements = probe
    grid = STYLE.grid - 1e-6
    for plan in placements.sheets:
        places = [("dot", m.x, m.y) for m in plan.marks if m.kind == "dot"]
        for part in plan.parts:
            sym = symbols.symbol(part.symbol, len(part.ys), part.ref.nc)
            places += [("pin", p.x, p.y) for p in symbols.place(sym, part.x, part.ys[0]).pins]
        numbers = [box for _, t, box in sheet_texts(built, plan) if t.role == "number"]
        found = hops(plan)
        # A jumper of a figure hops over the stubs that it does not join. The pins of a
        # figure are the two ends of each stub.
        for figure in plan.figures:
            for jumper in figure.jumpers:
                found += jumper.hops
                places += [("dot", x, y) for x, y in jumper.dots]
            for terminal in figure.terminals:
                if terminal.point is not None:
                    places += [("pin", *terminal.face(STYLE)), ("pin", *terminal.end(STYLE))]
        for x, y in found:
            for kind, px, py in places:
                assert math.hypot(px - x, py - y) >= grid, (plan.label, kind, (px, py), (x, y))
            for box in numbers:
                dx = max(box.x - x, 0, x - box.x - box.w)
                dy = max(box.y - y, 0, y - box.y - box.h)
                assert math.hypot(dx, dy) >= grid, (plan.label, "number", box, (x, y))


def test_each_dot_sits_on_lines_of_its_own_point(probe: tuple[BuiltProject, Placements]) -> None:
    for plan in probe[1].sheets:
        for dot in [m for m in plan.marks if m.kind == "dot"]:
            on = {
                piece.point
                for piece in plan.wires
                for a, b in pairwise(piece.points)
                if min(a[0], b[0]) <= dot.x <= max(a[0], b[0])
                and min(a[1], b[1]) <= dot.y <= max(a[1], b[1])
            }
            # A dot on no point sits where the build could not resolve the lines.
            assert on and on - {None} <= {dot.point}, (plan.number, dot, on)
            assert dot.point is None or dot.point in on, (plan.number, dot, on)


def shared_stretch(s: tuple, t: tuple) -> bool:
    """Say whether two straight lines lie along each other for some length."""
    (a, b), (c, d) = s, t
    for i in (0, 1):
        j = 1 - i
        if a[j] == b[j] == c[j] == d[j] and a[i] != b[i] and c[i] != d[i]:
            lo = max(min(a[i], b[i]), min(c[i], d[i]))
            hi = min(max(a[i], b[i]), max(c[i], d[i]))
            return hi - lo > 1e-6
    return False


def test_the_sheet_never_draws_a_short(probe: tuple[BuiltProject, Placements]) -> None:
    # A line of one point never runs along a line of another, and never ends on one.
    for plan in probe[1].sheets:
        lines = [(piece, s) for piece in plan.wires for s in pairwise(piece.points)]
        for i, (p, s) in enumerate(lines):
            for q, t in lines[i + 1 :]:
                if p.point != q.point:
                    assert not shared_stretch(s, t), (plan.number, p.point, q.point, s, t)
        for p in plan.wires:
            for end in (p.points[0], p.points[-1]):
                for q, (a, b) in lines:
                    if None not in (p.point, q.point) and p.point != q.point:
                        assert not (
                            min(a[0], b[0]) <= end[0] <= max(a[0], b[0])
                            and min(a[1], b[1]) <= end[1] <= max(a[1], b[1])
                        ), (plan.number, p.point, q.point, end)


def on_line(p: tuple[float, float], s: tuple) -> bool:
    """Say whether the point *p* lies on the straight line *s*."""
    (a, b) = s
    return min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def loose_ends(plan: SheetPlan) -> list[tuple[str | None, tuple[float, float]]]:
    """Return the point and the place of each end of a line that meets nothing.

    An end meets something when it lies on another line, on a pin of a
    part, on an arrow, an end terminal or an earth mark, or under the name
    of a rail. A branch of an `Or` that starts at a rail or a point starts
    at that name. The stub to an earth mark starts at pin "earth" of its
    part.
    """
    pins = set()
    for part in plan.parts:
        sym = symbols.symbol(part.symbol, len(part.ys), part.ref.nc)
        pins |= {(p.x, p.y) for p in symbols.place(sym, part.x, part.ys[0]).pins}
    marks = {(m.x, m.y) for m in plan.marks if m.kind != "dot"}
    # A label stands a gap away from the grid line where its line starts. The sum back to
    # that line can differ from it in the last bit, and `on_grid` gives the line's own place.
    on = STYLE.on_grid
    rails = {
        (label.x, on(label.y + STYLE.label_gap)) for label in plan.labels if label.role == "rail"
    }
    names = {
        (on(label.x - STYLE.text_gap), on(label.y + STYLE.label_gap))
        for label in plan.labels
        if label.role == "number"
    }
    found = []
    for i, piece in enumerate(plan.wires):
        for end in (piece.points[0], piece.points[-1]):
            if end in pins | marks | rails | names:
                continue
            others = [s for j, q in enumerate(plan.wires) if j != i for s in pairwise(q.points)]
            if not any(on_line(end, s) for s in others):
                found.append((piece.point, end))
    return found


def test_no_line_ends_in_the_air(probe: tuple[BuiltProject, Placements]) -> None:
    for plan in probe[1].sheets:
        assert loose_ends(plan) == [], plan.number


@pytest.mark.parametrize("rows", DEFECTS.values(), ids=DEFECTS)
def test_the_layout_draws_a_drawing_that_it_once_drew_wrong_right(
    tmp_path: Path, rows: str
) -> None:
    built = build_text(tmp_path, DEFECT_HEAD + rows, "panel.py")[1]
    probe = (built, whole(built))
    test_the_sheet_never_draws_a_short(probe)
    test_each_dot_sits_on_lines_of_its_own_point(probe)
    test_no_line_ends_in_the_air(probe)
    drawn = pieces(built)
    assert {w.id for w in built.wires if w.sheet is not None} <= set(drawn)
    for lines in drawn.values():
        assert one_piece(lines)


def test_every_pin_of_every_part_is_on_the_grid_on_the_sheet(
    probe: tuple[BuiltProject, Placements],
) -> None:
    for plan in probe[1].sheets:
        for part in plan.parts:
            sym = symbols.place(
                symbols.symbol(part.symbol, len(part.ys), part.ref.nc), part.x, part.ys[0]
            )
            for pin in sym.pins:
                assert whole_units(pin.x) and whole_units(pin.y), (plan.number, part.name, pin)


def test_every_line_is_a_whole_number_of_units_from_the_top_rail_and_from_the_left_rail(
    probe: tuple[BuiltProject, Placements],
) -> None:
    # The rails of a page's first block start at one y on every page (decisions #157), and
    # the left rail of every page stands at one x. Both are on the grid of the page.
    top, left = layout_module._rail_top(STYLE), layout_module._left_rail(STYLE)
    assert whole_units(top) and whole_units(left)
    for plan in probe[1].sheets:
        level, upright = level_and_upright(plan)
        for lo, hi, y, piece in level:
            assert whole_units(y - top), (plan.label, piece.wire, piece.point, y)
            # A hop ends a stretch off the grid, so only the ends of the whole line count.
            ends = {piece.points[0][0], piece.points[-1][0]} & {lo, hi}
            assert all(whole_units(x - left) for x in ends), (plan.label, piece.wire, ends)
        for x, lo, hi, piece in upright:
            assert whole_units(x - left), (plan.label, piece.wire, piece.point, x)
            assert whole_units(lo - top) and whole_units(hi - top), (plan.label, piece.wire, lo, hi)
        for part in plan.parts:
            assert all(whole_units(y - top) for y in part.ys), (plan.label, part.name)
            assert whole_units(part.x - left), (plan.label, part.name)


def test_every_line_of_a_figure_is_a_whole_number_of_units_from_the_rails(
    probe: tuple[BuiltProject, Placements],
) -> None:
    # The figure of a device drawn as a block is on the grid of the rows (decisions #178):
    # its body, each terminal, the two ends of each stub, and each end, dot and hop of a jumper.
    top, left = layout_module._rail_top(STYLE), layout_module._left_rail(STYLE)
    for plan in probe[1].sheets:
        for figure in plan.figures:
            box = figure.box
            places = [(box.x, box.y), (box.x + box.w, box.y + box.h)]
            for terminal in figure.terminals:
                places.append((terminal.x, terminal.y))
                places.append(terminal.face(STYLE))
                if terminal.point is not None:
                    places.append(terminal.end(STYLE))
            for jumper in figure.jumpers:
                places += [*jumper.ends, *jumper.dots, *jumper.hops]
            for x, y in places:
                assert whole_units(x - left), (plan.label, figure.device, x, y)
                assert whole_units(y - top), (plan.label, figure.device, x, y)


def test_the_leads_from_one_rail_hop_over_the_rails_beside_it(tumbler: BuiltProject) -> None:
    # On the power sheet, the leads from L1 hop over the rails of L2 and L3.
    hops = [p for p in whole(tumbler).sheet(2).wires if len(p.points) > 2 and p.wire is not None]
    assert hops


def test_the_rails_of_a_block_stand_in_the_order_of_its_lines_from_the_left(
    tmp_path: Path, tumbler: BuiltProject
) -> None:
    # Sam ruled on 2026-12-05 that rails keep the familiar order (decisions #147).
    rows = DEFECTS["a block that starts from a name of three points"]
    plan = whole(build_text(tmp_path, DEFECT_HEAD + rows, "panel.py")[1]).sheets[0]
    rails = {label.text: label.x for label in plan.labels if label.role == "rail"}
    assert rails["L1"] < rails["L2"] < rails["L3"]
    rails = {label.text: label.x for label in whole(tumbler).sheet(2).labels}
    assert rails["L1"] < rails["L2"] < rails["L3"]


def test_a_name_of_three_lines_is_written_once_beside_a_bracket_over_its_lines(
    tmp_path: Path,
) -> None:
    rows = DEFECTS["a block that starts from a name of three points"]
    plan = whole(build_text(tmp_path, DEFECT_HEAD + rows, "panel.py")[1]).sheets[0]
    assert sorted(label.text for label in plan.labels if label.role == "rail") == ["L1", "L2", "L3"]
    beside, over = [label for label in plan.labels if label.text == "T3"]
    assert (beside.point, over.point) == (None, None)
    to = sorted((m.x, m.y) for m in plan.marks if m.kind == "to")
    down = sorted((m.x, m.y) for m in plan.marks if m.kind == "from")
    assert (len(to), len(down)) == (3, 3)
    ends, bar = plan.brackets
    # The bracket stands right of the three arrows and reaches past the first and the last.
    xs = [x for x, _ in ends.points]
    ys = [y for _, y in ends.points]
    assert min(xs) > to[0][0] + 2 * STYLE.arrow
    assert beside.x > max(xs)
    assert (min(ys), max(ys)) == (to[0][1] - STYLE.arrow, to[-1][1] + STYLE.arrow)
    assert min(ys) < beside.y < max(ys)
    # The bar lies over the three arrows onto the rails, with the name centred above it.
    (left, level), (right, _) = bar.points
    assert (left, right) == (down[0][0] - STYLE.arrow, down[-1][0] + STYLE.arrow)
    assert level < down[0][1] - 2 * STYLE.arrow
    assert over.x == (left + right) / 2
    assert over.y < level


@pytest.mark.parametrize("lines", [1, 2, 3])
def test_a_motor_has_an_earth_pin_on_the_grid_under_its_ring_and_a_coil_has_none(
    lines: int,
) -> None:
    motor = symbols.symbol("motor", lines)
    pin = motor.pin("earth", 0)
    assert motor.earth is not None and pin is not None
    ring = motor.box
    assert pin.side == "bottom"
    assert pin.x == motor.width / 2
    assert whole_units(pin.x) and whole_units(pin.y)
    # The lead runs from the ring's bottom down to the pin, less than a grid step.
    lead = motor.earth.lead
    assert (lead.x1, lead.y1, lead.x2, lead.y2) == (pin.x, ring.y + ring.h, pin.x, pin.y)
    assert 0 <= pin.y - (ring.y + ring.h) < STYLE.grid
    # The description goes right of the ring, where a motor has no pin.
    assert motor.earth.description.x > ring.x + ring.w
    for name in ("coil", "contact"):
        assert symbols.symbol(name).earth is None
        assert symbols.symbol(name).pin("earth", 0) is None


def test_a_motors_earth_pin_gets_a_stub_to_an_earth_mark(tumbler: BuiltProject) -> None:
    plan = whole(tumbler).sheet(2)
    motors = [p for p in plan.parts if p.ref.device in ("MTR1", "MTR2")]
    assert [p.earth for p in motors] == [True, True]
    assert [p.earth for p in plan.parts if p.ref.device not in ("MTR1", "MTR2")].count(True) == 0
    earths = [m for m in plan.marks if m.kind == "earth"]
    assert len(earths) == 2
    for motor, mark in zip(motors, earths, strict=True):
        sym = symbols.symbol(motor.symbol, len(motor.ys))
        pin = symbols.place(sym, motor.x, motor.ys[0]).pin("earth", 0)
        assert pin is not None
        (stub,) = [w for w in plan.wires if w.points[0] == (pin.x, pin.y)]
        assert stub.points == ((pin.x, pin.y), (mark.x, mark.y))
        assert (mark.x, mark.y) == (pin.x, STYLE.on_grid(pin.y + STYLE.earth_stub))
        assert stub.wire == f"PE>{motor.ref.device}:E"
        assert stub.point == mark.point
    # Tumbler has one earth rail, so no mark names it. The file states no wire number.
    assert [label.text for label in plan.labels if label.role == "pin"] == ["E", "E"]
    assert not [label for label in plan.labels if label.text == "PE"]
    # The description stands right of the motor, clear of the stub.
    scene = ladder_sheet(tumbler, 2)
    part = by_ref(scene, "part")[motors[0].name]
    (text,) = [t for t in part.items if isinstance(t, Text) and t.text == "RotateMotor"]
    assert text.x > motors[0].box.x + motors[0].box.w
    assert motors[0].box.y < text.y < motors[0].box.y + motors[0].box.h


def test_an_earth_mark_names_its_rail_when_the_project_has_two_earth_rails(
    tmp_path: Path,
) -> None:
    head = DEFECT_HEAD.replace(
        'Motor("MTR2").pin(Earth, PE)', 'Motor("MTR2").pin(Earth, Rail("PE2", earth=True))'
    )
    assert head != DEFECT_HEAD
    rows = "    with power(L1, L2, L3):\n        load(MTR1)\n        load(MTR2)\n"
    plan = whole(build_text(tmp_path, head + rows, "panel.py")[1]).sheets[0]
    first, second = [m for m in plan.marks if m.kind == "earth"]
    names = {label.text: label for label in plan.labels if label.text in ("PE", "PE2")}
    assert set(names) == {"PE", "PE2"}
    for mark, name in ((first, names["PE"]), (second, names["PE2"])):
        assert name.x > mark.x + STYLE.earth_half
        assert mark.y < name.y < mark.y + STYLE.types["rail"].size
    # The count is of the project. A sheet that draws one of the two rails names it.
    block = "    with power(L1, L2, L3):\n"
    two = block + "        load(MTR1)\nwith Sheet('T'):\n" + block + "        load(MTR2)\n"
    sheets = whole(build_text(tmp_path, head + two, "panel.py")[1]).sheets
    for plan, rail in zip(sheets, ("PE", "PE2"), strict=True):
        assert len([m for m in plan.marks if m.kind == "earth"]) == 1
        assert [label.text for label in plan.labels if label.text in ("PE", "PE2")] == [rail]
    # One earth rail in the project: neither mark names it.
    plan = whole(build_text(tmp_path, DEFECT_HEAD + rows, "panel.py")[1]).sheets[0]
    assert len([m for m in plan.marks if m.kind == "earth"]) == 2
    assert not [label for label in plan.labels if label.text in ("PE", "PE2")]


def test_the_drops_of_a_row_and_the_split_of_an_or_put_line_one_rightmost(tmp_path: Path) -> None:
    from test_shapes import drawing

    block = "    with power(L1, L2, L3):\n"
    cases = {
        "drops": block
        + "        with wire(CB1):\n            load(MTR1)\n            load(MTR2)\n",
        "split": block + "        with wire(CB1, Or(CB2, CB3)): load(MTR1)\n",
    }
    for name, rows in cases.items():
        plan = whole(build_text(tmp_path, drawing(rows), "panel.py")[1]).sheets[0]
        breaker = next(p for p in plan.parts if p.ref.device == "CB1")
        after = min(p.x for p in plan.parts if p.x > breaker.x)
        _, upright = level_and_upright(plan)
        # The upright line that leaves each line of CB1, before the next symbol.
        xs = {top: x for x, top, _, _ in upright if breaker.x < x < after and top in breaker.ys}
        assert sorted(xs) == list(breaker.ys), name
        line1, line2, line3 = (xs[y] for y in breaker.ys)
        assert line1 > line2 > line3, name


def test_the_first_symbols_of_the_rows_that_start_from_the_same_lines_stand_in_one_column(
    tumbler: BuiltProject,
) -> None:
    plan = whole(tumbler).sheet(4)
    xs: dict[str, set[float]] = {}
    for part in plan.parts:
        xs.setdefault(part.name, set()).add(part.x)
    # The rows of the block start with these parts. Each lead is as long as the longest.
    block = ["FU1.path", "R4.contact", "LS4.path", "C1.aux", "C2.aux"]
    block += [f"PLC1.y[{n}]" for n in (1, 2, 3, 4)]
    assert len(set().union(*(xs[name] for name in block))) == 1
    # The two rows inside the row of FU1 start with LS1 and LS2.
    assert xs["LS1.contact"] == xs["LS2.contact"]
    assert xs["LS1.contact"] != xs["FU1.path"]


def number_xs(built: BuiltProject, number: int) -> dict[str, set[float]]:
    """Return the x of each wire number on the rows of sheet *number*, by the text of the number.

    The figure of a block prints the names of its points beside its own
    terminals, and those are left out.
    """
    found: dict[str, set[float]] = {}
    rows = tuple(
        item
        for item in ladder_sheet(built, number).items
        if not (isinstance(item, Group) and item.classes == ("figure",))
    )
    for _, _, t in labelled_texts(rows):
        if t.role == "number" and t.anchor == "middle":
            found.setdefault(t.text, set()).add(t.x)
    return found


def test_the_wire_numbers_of_lines_that_end_in_one_column_stand_in_one_column(
    tumbler: BuiltProject,
) -> None:
    xs = number_xs(tumbler, 4)
    # Sheet 4 prints "20" on the line into LS1 and on the line into LS2. One line starts at
    # FU1 and the other at the upright line of the split.
    assert len(xs["20"]) == 1
    # Every row ends in the column of the PLC inputs and the relay coils.
    ends = [xs[str(n)] for n in (1, 2, 3, 4, 5, 6, 9, 10, 11, 12)]
    assert len(set().union(*ends)) == 1
    # "24vdc" is on each line from the rail into the first symbol of a row.
    assert len(xs["24vdc"]) == 1
    # Sheet 2: the three lines into each motor, the supply and the transformer.
    xs = number_xs(tumbler, 2)
    assert len(set().union(*(xs[f"L{n}"] for n in range(4, 13)))) == 1


def numbered(plan: SheetPlan) -> dict[tuple[float, float], tuple[float, float]]:
    """Return the start x and the x of the wire number of each numbered line, by where the line ends."""
    found: dict[tuple[float, float], tuple[float, float]] = {}
    for piece in plan.wires:
        if piece.at is not None:
            found[piece.points[-1]] = (piece.points[0][0], piece.at)
    return found


def between(start: float, left: str, end: float, right: str) -> float:
    """Return the middle of a line between the pin names *left* and *right* at its two ends."""
    gap = 2 * STYLE.text_gap
    lo = start + (text_width(left, "pin", STYLE) if left else 0.0) + gap
    hi = end - (text_width(right, "pin", STYLE) if right else 0.0) - gap
    return (lo + hi) / 2


def test_a_wire_number_with_no_line_beside_it_stands_in_the_middle_between_the_texts_at_its_ends(
    tmp_path: Path,
) -> None:
    rows = "    with power(P):\n        with wire(LS1, LS2): load(R1)\n"
    plan = whole(build_text(tmp_path, OR_HEAD + rows, "panel.py")[1]).sheets[0]
    box = {p.ref.device: p.box for p in plan.parts}
    lines = numbered(plan)
    y = box["LS1"].y + box["LS1"].h / 2
    # From the rail, which prints nothing beside the line, to pin 1 of LS1.
    start, at = lines[(box["LS1"].x, y)]
    assert at == pytest.approx(between(start, "", box["LS1"].x, "1"))
    # From pin 2 of LS1 to pin 1 of LS2.
    start, at = lines[(box["LS2"].x, y)]
    assert at == pytest.approx(between(start, "2", box["LS2"].x, "1"))
    # From pin 2 of LS2 to pin A1 of R1.
    start, at = lines[(box["R1"].x, y)]
    assert at == pytest.approx(between(start, "2", box["R1"].x, "A1"))


def test_the_wire_numbers_of_the_lines_into_one_join_stand_in_one_column(tmp_path: Path) -> None:
    # `wire(LS1, Or(LS2, And(LS3, LS4), LS5))`: the lines from LS2, LS4 and LS5 end at one join.
    text = PINNED["wire numbers of the lines into one join at two xs, from a review"]
    plan = whole(build_text(tmp_path, text, "panel.py")[1]).sheets[0]
    box = {p.ref.device: p.box for p in plan.parts}
    out = {box[name].x + box[name].w for name in ("LS2", "LS4", "LS5")}
    into = {
        end: (start, at)
        for end, (start, at) in numbered(plan).items()
        if start in out and max(out) < end[0] < box["R1"].x
    }
    assert len(into) == 3
    (join,) = {end[0] for end in into}
    # The numbers stand in the middle of the stretch that the three lines share. It starts
    # past pin 2 of LS4, which is the rightmost start.
    (at,) = {at for _, at in into.values()}
    assert at == pytest.approx(between(max(out), "2", join, ""))


def test_a_row_too_long_for_the_sheet_moves_no_other_end_column_and_has_its_number_alone(
    tmp_path: Path,
) -> None:
    text = PINNED["a row past the frame that moved the end column of a short row, from a review"]
    st = STYLE
    plan = whole(build_text(tmp_path, text, "panel.py")[1]).sheets[0]
    box = {p.ref.device: p.box for p in plan.parts}
    (rail,) = {label.x for label in plan.labels if label.text == "N1"}
    assert rail > st.page_width
    # R2 hangs from the end x, `end_inset` left of the right rail, on the grid.
    hangs = rail - st.end_inset - box["R2"].w / 2
    assert box["R2"].x == hangs // st.grid * st.grid
    # The row of R1 ends where it does when it is the only row.
    alone = text.replace("        with wire(S[24]): load(R2)\n", "")
    assert alone != text
    only = whole(build_text(tmp_path, alone, "alone.py")[1]).sheets[0]
    (r1,) = [p.box for p in only.parts if p.ref.device == "R1"]
    assert box["R1"].x == r1.x > box["R2"].x
    # Each of the two lines into an end column has its number in the middle of its own line.
    lines = numbered(plan)
    for name in ("R1", "R2"):
        start, at = lines[(box[name].x, box[name].y + box[name].h / 2)]
        assert at == pytest.approx(between(start, "2", box[name].x, "A1"))


def test_the_room_for_a_column_of_wire_numbers_makes_no_row_too_long_for_the_sheet(
    tmp_path: Path,
) -> None:
    text = PINNED["a row that fits the sheet made too long for a wide wire number, from a review"]
    # The pinned drawing has 17 contacts in a row, which fitted the sheet on a grid of 6 pt.
    # On the grid of 0.1 inch, 14 contacts make the longest row that fits.
    text = text.replace("range(1, 18)", "range(1, 15)")
    st = STYLE
    plan = whole(build_text(tmp_path, text, "panel.py")[1]).sheets[0]
    box = {p.ref.device: p.box for p in plan.parts}
    # The right rail is on the last grid line that a rail stands on when every row fits.
    (rail,) = {label.x for label in plan.labels if label.text == "N1"}
    last = st.page_width - st.margin - st.zone_band - st.right_inset
    assert rail == pytest.approx(last // st.grid * st.grid)
    assert rail <= last < st.page_width
    # Both rows end on the end x. The row of R1 has no room for the wide number of the
    # line into R2, so its own number stands in the middle of its own line.
    hangs = rail - st.end_inset - box["R1"].w / 2
    assert box["R1"].x == box["R2"].x == pytest.approx(hangs // st.grid * st.grid)
    lines = numbered(plan)
    start, at = lines[(box["R1"].x, box["R1"].y + box["R1"].h / 2)]
    assert at == pytest.approx(between(start, "2", box["R1"].x, "A1"))
    # The row of R1 ends where it does when it is the only row.
    alone = text.replace('        with wire(LS30("W1234567890123456789")): load(R2)\n', "")
    assert alone != text
    only = whole(build_text(tmp_path, alone, "alone.py")[1]).sheets[0]
    (r1,) = [p.box for p in only.parts if p.ref.device == "R1"]
    assert box["R1"].x == r1.x


def test_the_wide_number_of_a_row_too_long_for_the_sheet_puts_no_other_line_out_of_its_group(
    tmp_path: Path,
) -> None:
    name = "a row past the frame whose wide wire number put a row that fits out of its group"
    # The pinned drawing has 17 contacts in the row of R2, which fitted the sheet on a grid of
    # 6 pt. On the grid of 0.1 inch, 14 contacts make the longest row that fits.
    text = PINNED[f"{name}, from a review"].replace("S[25:42]", "S[25:39]")
    plan = whole(build_text(tmp_path, text, "panel.py")[1]).sheets[0]
    box = {p.ref.device: p.box for p in plan.parts}
    # The row of R1 is too long for the sheet, and the rows of R2 and R3 end on the end x.
    assert box["R1"].x > box["R2"].x == box["R3"].x
    lines = numbered(plan)
    into = {n: lines[(box[n].x, box[n].y + box[n].h / 2)] for n in ("R1", "R2", "R3")}
    # The numbers of the lines into R2 and R3 share the stretch that starts past the
    # 14 contacts of R2's row.
    start = max(into["R2"][0], into["R3"][0])
    assert into["R2"][1] == into["R3"][1] == pytest.approx(between(start, "2", box["R2"].x, "A1"))
    assert into["R1"][1] == pytest.approx(between(into["R1"][0], "2", box["R1"].x, "A1"))


def test_a_nested_block_with_a_ret_of_its_own_has_its_right_rail_in_a_lane_of_its_own(
    tmp_path: Path,
) -> None:
    rows = DEFECTS["a nested block with a ret= of its own"]
    plan = whole(build_text(tmp_path, DEFECT_HEAD + rows, "panel.py")[1]).sheets[0]
    rails = {label.text: label.x for label in plan.labels if label.role == "rail"}
    # N2 is the rail of the block inside. It stands a line's gap left of N1.
    assert rails["N1"] - rails["N2"] == pytest.approx(STYLE.line_gap)
    _, upright = level_and_upright(plan)
    tops = {name: min(top for x, top, _, _ in upright if x == rails[name]) for name in rails}
    bottoms = {name: max(low for x, _, low, _ in upright if x == rails[name]) for name in rails}
    assert tops["N1"] < tops["N2"] < bottoms["N2"] < bottoms["N1"]


def test_a_group_of_cores_stands_in_one_column_past_the_rails(tmp_path: Path) -> None:
    from test_cables import GOOD

    built = build_text(tmp_path, GOOD["several named cores"], "panel.py")[1]
    (plan,) = whole(built).sheets
    cores = [p for p in plan.parts if p.kind == "core"]
    assert [p.name for p in cores] == ["C:BK", "C:BU/WH", "C:24V"]
    assert len({p.x for p in cores}) == 1
    rails = [label.x for label in plan.labels if label.role == "rail"]
    assert cores[0].x > max(rails) + STYLE.hop


def test_the_labels_of_rails_that_start_from_named_points_stand_apart(tmp_path: Path) -> None:
    from test_cables import GOOD

    built = build_text(tmp_path, GOOD["group with a name of its own"], "panel.py")[1]
    for plan in whole(built).sheets:
        boxes = [
            text_box(label.x, label.y, label.text, label.role, label.anchor)
            for label in plan.labels
            if label.role == "rail"
        ]
        assert len(boxes) >= 3
        for i, a in enumerate(boxes):
            assert not any(overlaps(a, b) for b in boxes[i + 1 :])


def test_blocks_that_start_from_the_same_rails_share_one_bus(tumbler: BuiltProject) -> None:
    plan = whole(tumbler).sheet(2)
    # Three blocks start from L1, L2 and L3, so each rail is named once, at the top.
    names = sorted(label.text for label in plan.labels if label.role == "rail")
    assert names == ["L1", "L2", "L3"]
    # Each rail runs down without a break, with a dot at each tap but the last.
    rails = {label.text: label.x for label in plan.labels if label.role == "rail"}
    dots = {(m.x, m.y) for m in plan.marks if m.kind == "dot"}
    assert {name: sum(1 for x, _ in dots if x == rails[name]) for name in rails} == {
        "L1": 2,
        "L2": 2,
        "L3": 2,
    }


def test_the_right_rail_is_set_from_the_rows_and_the_loads_stand_in_one_column(
    tumbler: BuiltProject,
) -> None:
    st = STYLE
    col_w = (st.page_width - 2 * st.margin) / st.zone_columns
    lines = [st.margin + i * col_w for i in range(1, st.zone_columns)]
    plan = whole(tumbler).sheet(6)
    (rail,) = {label.x for label in plan.labels if label.text == "T1 / 24vac-B"}
    assert rail in lines
    assert st.page_width / 2 <= rail < st.page_width - st.margin - st.zone_band - st.right_inset
    ends = [p for p in whole(tumbler).sheet(4).parts if p.ref.device in ("PLC1", "R5-8")]
    ends = [p for p in ends if p.symbol != "plc_output"]
    assert len({p.box.x + p.box.w / 2 for p in ends}) == 1


def test_a_line_drops_a_short_way_past_a_terminal_with_the_dot_clear_of_its_pin(
    tumbler: BuiltProject,
) -> None:
    plan = whole(tumbler).sheet(8)
    (terminal,) = [p for p in plan.parts if p.name == "TB4:2"]
    right = terminal.x + symbols.symbol("terminal").width
    dots = {(m.x, m.y) for m in plan.marks if m.kind == "dot"}
    assert (right, terminal.ys[0]) not in dots
    assert (right + STYLE.branch, terminal.ys[0]) in dots


def test_no_dot_sits_on_a_pin(probe: tuple[BuiltProject, Placements]) -> None:
    for plan in probe[1].sheets:
        dots = {(m.x, m.y) for m in plan.marks if m.kind == "dot"}
        for part in plan.parts:
            sym = symbols.symbol(part.symbol, len(part.ys), part.ref.nc)
            for pin in symbols.place(sym, part.x, part.ys[0]).pins:
                assert (pin.x, pin.y) not in dots, (plan.number, part.name, pin)


def test_a_transformer_on_two_lines_is_about_as_tall_as_a_coil() -> None:
    assert symbols.symbol("transformer", 2).box.h >= 2 * STYLE.symbols.coil_radius


def test_tumbler_burner_loop_draws_its_parts_and_terminals(tumbler: BuiltProject) -> None:
    scene = ladder_sheet(tumbler, 8)
    assert set(by_ref(scene, "part")) == {
        "LS3.contact",
        "R4.coil",
        "MTR2.speed",
        "TS1.contact",
        "TS2.contact",
        "R3.call",
        "R3.valve",
        "SV1.coil",
    }
    assert set(by_ref(scene, "terminal")) == {"TB4:1", "TB4:2", "TB4:3", "TB4:4"}
    # A part drawn as a box with one pin prints its tag and its pin once.
    assert text_in(by_ref(scene, "part")["R3.valve"]) == ["R3:2"]
    assert {"R5-8:11", "R4:A1", "T1:24v-3", "R3:2"} <= set(by_ref(scene, "point"))


def test_the_layout_places_every_sheet_and_the_draw_pass_reads_only_its_placements(
    tumbler: BuiltProject,
) -> None:
    placements = whole(tumbler)
    assert [p.number for p in placements.sheets] == [s.number for s in tumbler.sheets]
    for plan in placements.sheets:
        assert svg(draw_sheet(tumbler, plan)) == svg(ladder_sheet(tumbler, plan.number))
    with pytest.raises(KeyError):
        placements.sheet(99)


def test_the_layout_gives_each_part_its_lines_and_the_box_of_its_ink(
    tumbler: BuiltProject,
) -> None:
    plan = whole(tumbler).sheet(8)
    parts = {p.name: p for p in plan.parts}
    coil = parts["R4.coil"]
    assert (coil.kind, coil.symbol) == ("part", "coil")
    (y,) = coil.ys
    r = STYLE.symbols.coil_radius
    assert (coil.box.y, coil.box.h) == (y - r, 2 * r)
    assert coil.box.x == coil.x
    assert {p.kind for p in plan.parts if p.name.startswith("TB4:")} == {"terminal"}
    # Every wire that a row on the sheet asks for has a placed piece.
    assert {w.wire for w in plan.wires} >= sheet_wires(tumbler, 8)


def test_tumbler_draws_the_blue_lead_of_ls4_as_a_stub_to_0vdc(tumbler: BuiltProject) -> None:
    # LS4's BU is pinned to 0vdc. The prox draws it as a stub under the symbol, ending at
    # the name 0vdc, and no line crosses the rung (decisions #175).
    plan = next(s for s in layout(tumbler).sheets if s.number == 4)
    ls4 = next(p for p in plan.parts if p.ref.device == "LS4")
    assert ls4.ret
    point = next(p.id for p in tumbler.points if "LS4:BU" in p.pins)
    box = ls4.box
    middle = box.x + box.w / 2
    stubs = [m for m in plan.marks if m.kind == "stub" and m.point == point and m.x == middle]
    assert len(stubs) == 1
    assert box.y + box.h < stubs[0].y < box.y + box.h + 30
    names = [t for t in plan.labels if t.role == "rail" and t.x == stubs[0].x]
    assert [(t.text, t.anchor) for t in names] == [("0vdc", "middle")]
    assert [t.text for t in plan.labels if t.role == "pin" and t.text == "BU"] == ["BU"]


def test_tumbler_draws_v1_of_plc1_once_on_sheet_4(tumbler: BuiltProject) -> None:
    # Y1 to Y4 share V1. The row of Y1 draws it, and the rows after it draw no name or
    # line to it (decisions #175).
    plan = next(s for s in layout(tumbler).sheets if s.number == 4)
    outputs = {p.name: p.hidden for p in plan.parts if p.name.startswith("PLC1.y")}
    assert outputs == {
        "PLC1.y[1]": (),
        "PLC1.y[2]": (0,),
        "PLC1.y[3]": (0,),
        "PLC1.y[4]": (0,),
    }
