"""The ladder sheet: its scene, its SVG and its zone references.

The small drawing below has a fuse with a rating, a branch, an `Or`, an NC
contact, terminals of a strip, and loads that return to the right rail. The
power drawing has a breaker and an overload with their ratings. The Tumbler
cases render every sheet of the answer key.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import replace
from pathlib import Path

import page_checks
import pytest
from one_plc_sheet import tumbler_with_one_plc_sheet
from test_build import TUMBLER, build_text
from test_resolve import reverse, shuffle
from test_symbols import boxed, use_flipped, whole_units
from test_wirelist import without_supply_terminals

import ferrule
from ferrule import symbols
from ferrule.built import BuiltProject, BuiltWire
from ferrule.fonts import text_box, text_width
from ferrule.grid.layers import AtSlot
from ferrule.grid.page import Package, package
from ferrule.ids import PinId, WireId
from ferrule.ladder import ladder_sheet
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
from ferrule.style import STYLE, Pen, Style, Type
from ferrule.svg import svg
from ferrule.wirelist import wire_list
from ferrule.xref import reference, zone

SVG = "{http://www.w3.org/2000/svg}"

SMALL = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, Fuse, Horn, LimitSwitch, TempSwitch

Project("Small")
L1, N = Rail.supply("L1", "N")
MAIN = Location("Main")
with MAIN:
    FU1 = Fuse("FU1", amps=2)
    LS1 = LimitSwitch("LS1", "Door")
    LS2 = LimitSwitch("LS2")
    TS1 = TempSwitch("TS1")
    CR1 = ControlRelay("CR1")
    AS1 = Horn("AS1")
    TB1 = Strip("TB1", T=Terminals(2))

with Sheet("Control"):
    with power(L1, ret=N):
        with wire(FU1("1")):
            with wire(TB1[1], Or(LS1.no("2"), LS2.no), TS1.nc("3")):   load(CR1.coil)
            with wire(CR1.contact("4"), TB1[2]):               load(AS1)
"""

PARTS = {
    "FU1.poles",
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
L1, N = Rail.supply("L1", "N")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    CR1 = ControlRelay("CR1")

with Sheet("Control"):
    with power(L1, ret=N):
        with wire(LS4.no("1"), Or(LS1.no, LS2.no, LS3.no), CR1.contact("2")):   load(CR1.coil)
"""

POWER = """\
from ferrule import *
from ferrule.hardware.generic import Breaker, Contactor, Motor, Overload

Project("Power")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3, amps=15)
    OL1 = Overload("OL1", amps=(2.5, 4)).spare("95", "96", "97", "98")
    C1 = Contactor("C1").mount(OL1).spare("A1", "A2")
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
    """Return the text of the id of each wire that a row on sheet *number* asks for."""
    return {str(w.id) for w in built.wires if w.sheet == number}


def point_text(wire: BuiltWire) -> str:
    """Return the text that the group of the point of *wire* carries: empty for a bar on no point."""
    return "" if wire.point is None else str(wire.point)


KINDS = ("part", "terminal", "core", "point", "wire")
"""The classes of the groups of what a sheet draws in the built project."""


def texts_in(group: Group) -> list[Text]:
    """Return the texts of *group*, in the groups of its cells and of its texts too.

    The grid puts each cell and each text of a page in a group of its own
    inside the group of what it draws (`ferrule.grid.draw`).
    """
    found = []
    for item in group.items:
        if isinstance(item, Text):
            found.append(item)
        elif isinstance(item, Group) and item.classes[0] not in KINDS:
            found += texts_in(item)
    return found


def text_in(group: Group) -> list[str]:
    return [t.text for t in texts_in(group)]


def all_text(group: Group) -> list[str]:
    """Return the text in *group* and in the groups inside it."""
    return text_in(group) + [t for g in groups(group) if g.classes[0] in KINDS for t in text_in(g)]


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
    assert set(points) >= {point_text(w) for w in small.wires if w.sheet == number}
    assert {g.classes for g in points.values()} == {("point",)}


def test_a_wire_group_sits_inside_the_group_of_its_point(small: BuiltProject) -> None:
    scene = ladder_sheet(small, small.sheets[0].number)
    point_of = {str(w.id): point_text(w) for w in small.wires}
    for point, group in by_ref(scene, "point").items():
        for wire in groups(group):
            if wire.classes[0] not in ("cell", "layer"):
                assert wire.classes == ("wire",)
                assert point_of[dict(wire.data)["wire"]] == point


def test_a_group_with_no_data_carries_no_kind_class(small: BuiltProject) -> None:
    scene = ladder_sheet(small, small.sheets[0].number)
    for group in groups(scene):
        if not group.data:
            assert set(group.classes) <= {"border", "notes", "reference"}, group.classes


def test_every_wire_has_an_id_that_no_other_wire_has(small: BuiltProject) -> None:
    ids = [str(w.id) for w in small.wires]
    assert all(ids)
    assert len(ids) == len(set(ids))
    fuse = next(w for w in small.wires if w.end == PinId("FU1", "1"))
    assert str(fuse.id) == "L1>FU1:1"


def test_wire_ids_and_places_do_not_change_when_the_rows_and_declarations_are_reordered(
    tmp_path: Path,
) -> None:
    path = tmp_path / "tumbler.py"
    path.write_text(TUMBLER.read_text(encoding="utf-8"), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    # The order may change which terminal of a bank a wire gets, until the lock holds it.
    ferrule.write_lock(built)
    wires = built.wires
    forward = {w.id: (w.file, w.line) for w in wires}
    assert len(forward) == len(wires)
    for other in (reverse(ferrule.record(path)), shuffle(ferrule.record(path), 3)):
        assert {w.id: (w.file, w.line) for w in ferrule.build(other).wires} == forward
    # Without the lock, only the terminals of the supplies may differ.
    no_lock = tmp_path / "none" / "ferrule.lock"
    for other in (reverse(ferrule.record(path)), shuffle(ferrule.record(path), 3)):
        free = ferrule.build(other, lock=no_lock)
        assert sorted(without_supply_terminals(free)) == sorted(without_supply_terminals(built))


def test_a_wire_that_a_row_and_a_declaration_ask_for_keeps_the_row_sheet() -> None:
    built = ferrule.build(ferrule.record(TUMBLER))
    # A `.pin()` earlier in the file asks for each of these wires too.
    expected = {
        "PWS1:+>24vdc": 3,
        "TB2:2>PLC1:V1": 5,
        "TB3:2>R5-8:15": 7,
        "PWS1:->0vdc": 3,
    }
    sheets = {str(w.id): w.sheet for w in built.wires}
    assert {wire: sheets[wire] for wire in expected} == expected
    rows = {f"{row.start}>{row.end}": row.page for row in wire_list(built)}
    # The wire lands on the terminal of ZL1 that is tied to V1.
    lands = {"TB2:2>PLC1:V1": "TB2:2>ZL1:V1"}
    printed = {lands.get(wire, wire): str(sheet) for wire, sheet in expected.items()}
    assert {wire: rows[wire] for wire in printed} == printed


def test_each_pin_that_a_row_lands_on_names_its_wire(small: BuiltProject) -> None:
    named: set[WireId] = set()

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
    assert set(wires) == {str(w.id) for w in built.wires}
    # The wire that leaves the `Or` lands on CR1.contact and runs from the first branch's end.
    # Each other branch is joined to the one before it, and the ids name the ends as the row
    # draws them.
    leaves = next(w for w in built.wires if w.end == PinId("CR1", "13"))
    assert str(leaves.id) == "LS1:14>CR1:13"
    joins = {str(w.id): str(w.end) for w in built.wires if str(w.id).endswith(">LS1:14")}
    assert joins == {"LS2:14>LS1:14": "LS1:14", "LS3:14>LS1:14": "LS2:14"}
    # The line into CR1.contact ends where its symbol starts, and it is in the wire's group.
    part = lines_in(by_ref(scene, "part")["CR1.contact"])
    starts = {end for line in part for end in ((line.x1, line.y1), (line.x2, line.y2))}
    into = lines_in(wires[str(leaves.id)])
    assert starts & {(line.x2, line.y2) for line in into}
    top = min(line.y1 for line in into)
    for wire in joins:
        drawn = lines_in(wires[wire])
        assert drawn, wire
        # A join runs from its branch's end, below the first branch, up to the line of the Or.
        assert min(min(line.y1, line.y2) for line in drawn) >= top
        assert max(max(line.y1, line.y2) for line in drawn) > top


def test_a_wire_that_a_page_joins_through_two_names_of_its_point_has_its_lines(
    tmp_path: Path,
) -> None:
    import test_shapes as shapes

    # X2 is the point of LS2:14, and X3 the point of LS8:14. LS2:14>R5:A1 leaves LS2 for the name
    # X2 under it, and it comes back at the name X2 in front of R5. LS8:14>LS2:14 leaves LS8 for
    # the name X3, which joins X2 at the Or in front of R5.
    text = shapes._drawing("rails", "an or of names", "only", 1)
    built = build_text(tmp_path, text, "names.py")[1]
    scene = ladder_sheet(built, built.sheets[0].number)
    wires = by_ref(scene, "wire")
    assert set(wires) == {str(w.id) for w in built.wires}
    joins = {"LS2:14>R5:A1", "LS8:14>LS2:14"}
    assert joins <= set(wires)

    # The line into R5 ends where the coil starts, and it is in the group of LS2:14>R5:A1.
    def ends(lines: list[Line]) -> set[tuple[float, float]]:
        return {
            (round(x, 2), round(y, 2))
            for line in lines
            for x, y in ((line.x1, line.y1), (line.x2, line.y2))
        }

    coil = ends(lines_in(by_ref(scene, "part")["R5.coil"]))
    assert coil & ends(lines_in(wires["LS2:14>R5:A1"]))
    # Each wire runs on two rows: from its pin to a name, and from a name to the Or.
    for wire in joins:
        assert len({line.y1 for line in lines_in(wires[wire]) if line.y1 == line.y2}) >= 2, wire


def test_a_wire_into_an_or_is_not_in_the_group_of_the_lane_above_its_branch(tmp_path: Path) -> None:
    from pinned_shapes import PINNED

    from ferrule.grid.owners import owners
    from ferrule.grid.sheet import composed

    # LS8:14>LS3:14 joins the lane of an Or at track 13, below the tee at track 12 where the lane
    # turns to TB:4. Each branch ran its own upright to the top before, so the stamps put the wire
    # on the lane above its branch too, and its group took the tee to TB:4.
    text = PINNED["a wire that the build names at two places, seed 865"]
    built = build_text(tmp_path, text, "seed.py")[1]
    (sheet,) = [sheet for sheet in built.sheets if sheet.blocks]
    found = owners(composed(built, sheet))
    mine = [node for node, wire in found.cells.items() if str(wire) == "LS8:14>LS3:14"]
    assert mine
    assert min(track for track, _, _ in mine) == 13
    assert str(found.cells[12, 12, "ESW"]) != "LS8:14>LS3:14"


def lines_in(group: Group) -> list[Line]:
    """Return the lines of *group*, in the groups of its cells and of its texts too."""
    found = []
    for item in group.items:
        if isinstance(item, Line):
            found.append(item)
        elif isinstance(item, Group) and item.classes[0] not in KINDS:
            found += lines_in(item)
    return found


OR_HEAD = """\
from ferrule import *
from ferrule.hardware.generic import ControlRelay, LimitSwitch

P, Q, N1 = Rail.supply("P", "Q", "N1")
with Location("Main"):
    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")
    LS3, LS4 = LimitSwitch("LS3"), LimitSwitch("LS4")
    R1 = ControlRelay("R1").pin(Return, N1).spare("contact")
    R2 = ControlRelay("R2").pin(Return, N1).spare("contact")
with Sheet("S"):
"""
# Each branch of an `Or` can end at a part, a point, a rail, another `Or` or an `And`.
ORS = {
    "point last": "    with power(P):\n        with wire(LS1.no) as X: load(R2)\n"
    "    with power(P):\n        with wire(Or(LS2.no, X)): load(R1)\n",
    "point first": "    with power(P):\n        with wire(LS1.no) as X: load(R2)\n"
    "    with power(P):\n        with wire(Or(X, LS2.no)): load(R1)\n",
    "rail": "    with power(P):\n        with wire(LS1.no): load(R2)\n"
    "    with power(Q):\n        with wire(Or(LS2.no, P)): load(R1)\n",
    "nested": "    with power(P):\n        with wire(Or(LS1.no, And(LS2.no, Or(LS3.no, LS4.no)))): load(R1)\n",
    "two in series": "    with power(P):\n        with wire(Or(LS1.no, LS2.no), Or(LS3.no, LS4.no)): load(R1)\n",
    "rows in the body": "    with power(P):\n        with wire(Or(LS1.no, LS2.no)):\n"
    "            load(R1)\n            load(R2)\n",
}


def drawings() -> dict[str, str]:
    from test_bank_terminal import OR_ENDS
    from test_cables import GOOD as CABLES
    from test_strips import GOOD as STRIPS

    return {
        **{f"strips, {k}": v for k, v in STRIPS.items()},
        **{f"cables, {k}": v for k, v in CABLES.items()},
        **{f"bank terminal, {k}": v for k, v in OR_ENDS.items()},
    }


def test_a_part_shows_its_tag_its_pins_its_rating_and_its_description(small: BuiltProject) -> None:
    scene = ladder_sheet(small, small.sheets[0].number, replace(STYLE, border="zones"))
    parts = by_ref(scene, "part")
    assert text_in(parts["FU1.poles"]) == ["FU1", "1", "2", "2 A"]
    assert text_in(parts["LS1.contact"]) == ["LS1", "13", "14", "Door"]
    assert text_in(by_ref(scene, "terminal")["TB1:1"]) == ["TB1-1"]
    # In the coil's contact list, the pins of the contact that it moves and the zone of the
    # middle of the contact's lines.
    contact = lines_in(parts["CR1.contact"])
    xs = [x for line in contact for x in (line.x1, line.x2)]
    ys = [y for line in contact for y in (line.y1, line.y2)]
    middle = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
    zone = reference(small.sheets[0].number, *middle, replace(STYLE, border="zones"))
    assert text_in(parts["CR1.coil"]) == ["CR1", "A1", "A2", "13", "14", f"({zone})"]
    # The grid draws the contact in row C, column 2. A change that moves it fails here first.
    assert zone == "2-C-2"


def test_a_box_centers_the_one_pin_name_of_each_line() -> None:
    built = ferrule.build(ferrule.record(TUMBLER))
    group = by_ref(ladder_sheet(built, 2), "part")["PWS1.input"]
    texts = [t for t in texts_in(group) if t.role == "pin"]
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
        assert rail.name in all_text(points[str(rail.id)])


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
    # The border of the iec preset prints the zones alone. The us preset prints line numbers too.
    scene = ladder_sheet(small, small.sheets[0].number, replace(STYLE, border="zones"))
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
                href="8",
            ),
        ),
    )
    root = ET.fromstring(svg(scene, files={"8": "wash #1.page-8.svg"}))
    (link,) = root.iter(f"{SVG}a")
    assert link.attrib["href"] == "wash%20%231.page-8.svg"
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
        pens=replace(Style().pens, link=Pen(0.25, 3)),
        types=replace(Style().types, tag=Type(9, bold=True)),
    )
    root = ET.fromstring(svg(Scene(10, 10), style))
    (block,) = root.iter(f"{SVG}style")
    rules = (block.text or "").split()
    assert ".link{stroke-width:0.25;stroke-dasharray:3}" in rules
    assert "text.tag{font-size:9px;font-weight:bold}" in rules
    assert ".line{stroke-width:0.8}" in rules
    # A page with no text of the role "package" has no rule for it (`test_cover.py`).
    sized = [r.partition("{")[0] for r in rules if r.startswith("text.")]
    assert sized == [f"text.{role}" for role, _ in STYLE.types.items() if role != "package"]
    assert len([r for r in rules if r.startswith(".") and "stroke" in r]) == len(STYLE.pens.items())


def test_a_wire_number_keeps_line_clear_from_the_line_above_its_own() -> None:
    # The number stands `label_gap` over its line, and the next line up is `line_gap` away.
    box = text_box(0, -STYLE.label_gap, "8", "number", "middle")
    assert STYLE.line_gap + box.y >= STYLE.line_clear


def test_the_grid_is_a_tenth_of_an_inch_and_the_sizes_that_place_pins_are_whole_units() -> None:
    assert STYLE.grid == STYLE.pitch.unit == 7.2
    for size in (
        STYLE.line_gap,
        STYLE.lead,
        STYLE.earth_stub,
        STYLE.row_clear,
        STYLE.block_gap,
    ):
        assert whole_units(size)


def test_a_roomier_pitch_changes_the_gaps_and_not_the_unit() -> None:
    # A density setting is another set of counts on the same unit.
    roomy = replace(STYLE, pitch=replace(STYLE.pitch, row_gap=2, block_gap=4))
    assert roomy.grid == STYLE.grid
    assert roomy.row_clear == 2 * STYLE.grid and roomy.block_gap == 4 * STYLE.grid
    assert roomy.line_gap == STYLE.line_gap


def test_on_grid_gives_two_sums_that_reach_one_grid_line_the_same_place() -> None:
    unit = STYLE.grid
    sums = {STYLE.on_grid(a * unit + (30 - a) * unit) for a in range(31)}
    assert sums == {30 * unit}
    assert STYLE.on_grid(100.0) == 100.0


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

(L1,) = Rail.supply("L1")
with Location("Main"):
    S1 = Odd("S1").spare("1", "2")
    S2 = Odd("S2").spare("1", "2")
"""


def test_a_symbol_that_the_set_does_not_have_is_one_warning_at_the_type(tmp_path: Path) -> None:
    built = build_text(tmp_path, ODD, "odd.py")[1]
    (found,) = [f for f in built.findings if f.code == "symbol-unknown"]
    assert found.level == "warning"
    assert found.where.line == 6
    assert 'the type Odd has symbol="lmit_switch"' in found.message
    # docs/gen_symbols.py writes this page.
    assert "https://pyrung.com/ferrule/devices/symbols/" in (found.hint or "")


TWO_RETURNS = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import ControlRelay
from ferrule.parts import Load

class Heater(Device):
    element = Load("1", Return("2"), Return("3"), default=True)

P, N1, N2 = Rail.supply("P", "N1", "N2")
with Location("Main"):
    H1 = Heater("H1").pin("3", N2)
    R1 = ControlRelay("R1").spare("contact")
with Sheet("S"):
    with power(P, ret=N1):
        load(H1)
        load(R1)
"""


def test_a_core_of_a_cable_is_drawn_as_a_core(tmp_path: Path) -> None:
    from test_cables import GOOD

    built = build_text(tmp_path, GOOD["motor"], "panel.py")[1]
    scene = ladder_sheet(built, built.sheets[0].number)
    cores = by_ref(scene, "core")
    # The capsule over the three cores of the motor's row is one group, which names each core,
    # as the group of a span names each part.
    assert set(cores) == {"CBL2:1 CBL2:2 CBL2:3", "CBL2:GNYE"}
    assert {g.classes for g in cores.values()} == {("core",)}
    assert {dict(g.data)["cable"] for g in cores.values()} == {"CBL2"}
    assert "terminal" not in {key for g in groups(scene) for key, _ in g.data}


def test_each_terminal_that_a_row_names_on_several_lines_has_a_group_of_its_own(
    tmp_path: Path,
) -> None:
    text = (
        "from ferrule import *\n"
        "from ferrule.hardware.generic import *\n"
        'MAIN = Location("Main")\n'
        'L1, L2, L3 = Rail.supply("L1", "L2", "L3")\n'
        'PE = Rail.earth("PE")\n'
        "with MAIN:\n"
        '    TB = Strip("TB", T=Terminals(3))\n'
        '    MTR1 = Motor("MTR1").pin(Earth, PE)\n'
        'with Sheet("Motor"):\n'
        "    with power(L1, L2, L3):\n"
        "        with wire(TB[1, 2, 3]):\n"
        "            load(MTR1)\n"
    )
    built = build_text(tmp_path, text, "panel.py")[1]
    terminals = by_ref(ladder_sheet(built, built.sheets[0].number), "terminal")
    assert set(terminals) == {"TB:1", "TB:2", "TB:3"}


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
    style = replace(STYLE, types=replace(STYLE.types, tag=Type(10, bold=True), pin=Type(10)))
    assert text_width("!!", "pin", style) == pytest.approx(5.56)
    assert text_width("!!", "tag", style) == pytest.approx(6.66)
    # Adobe's Symbol: "→" is 987 wide. A character that no table lists counts as an em.
    assert text_width("→", "pin", style) == pytest.approx(9.87)
    assert text_width("開", "pin", style) == pytest.approx(10)
    box = text_box(100, 50, "!!", "pin", "end", style)
    assert (box.x + box.w, box.y < 50 < box.y + box.h) == (100, True)


def test_tumbler_has_no_unknown_symbol(tumbler: BuiltProject) -> None:
    assert [f for f in tumbler.findings if f.code == "symbol-unknown"] == []


DEFECT_HEAD = """\
from ferrule import *
from ferrule.hardware.generic import Breaker, ControlRelay, LimitSwitch, Motor

P, Q, N1, N2 = Rail.supply("P", "Q", "N1", "N2")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1, LS2, LS3 = LimitSwitch("LS1"), LimitSwitch("LS2"), LimitSwitch("LS3")
    R1, R2, R3, R4 = (ControlRelay(f"R{n}").spare("contact") for n in (1, 2, 3, 4))
    CB1 = Breaker("CB1", poles=3)
    MTR1, MTR2 = Motor("MTR1").pin(Earth, PE), Motor("MTR2").pin(Earth, PE)
with Sheet("S"):
"""
# Drawings that an earlier layout drew wrong. They are in the probe set.
DEFECTS = {
    # N2 has a right rail of its own, left of N1's.
    "a nested block with a ret= of its own": "    with power(P, ret=N1):\n"
    "        with wire(LS1.no) as X:\n"
    "            load(R1)\n"
    "            with power(X, ret=N2):\n"
    "                load(R2)\n"
    "            with power(X):\n"
    "                load(R3)\n"
    "        load(R4)\n",
    # The line from LS3 stops short of the branches, which start at X and Y.
    "an or whose branches all start at points": "    with power(P):\n"
    "        with wire(LS1.no) as X: load(R2)\n"
    "    with power(P):\n"
    "        with wire(LS2.no) as Y: load(R3)\n"
    "    with power(Q):\n"
    "        with wire(LS3.no, Or(X, Y)): load(R1)\n",
    # A line runs from LS1 to the lane that drops to R1 and R2.
    "a row whose first body item is a block": "    with power(P, ret=N1):\n"
    "        with wire(LS1.no) as X:\n"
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


def earth_names(found: Package) -> list[list[str]]:
    """Return the name beside each earth mark of each page of *found*, or "" for none."""
    out: list[list[str]] = []
    for page in found.pages:
        put = page.placed
        names = {
            entry.at.glyph: entry.text
            for entry in put.entries
            if entry.layer == "stubs" and isinstance(entry.at, AtSlot) and entry.at.name == "rail"
        }
        out.append([names.get(s.glyph, "") for s in put.grid.stubs if s.name == "earth"])
    return out


def test_an_earth_mark_names_its_rail_when_the_project_has_two_earth_rails(
    tmp_path: Path,
) -> None:
    head = DEFECT_HEAD.replace(
        'Motor("MTR2").pin(Earth, PE)', 'Motor("MTR2").pin(Earth, Rail.earth("PE2"))'
    )
    assert head != DEFECT_HEAD
    rows = "    with power(L1, L2, L3):\n        load(MTR1)\n        load(MTR2)\n"
    built = build_text(tmp_path, head + rows, "panel.py")[1]
    found = package(built)
    assert earth_names(found) == [["PE", "PE2"]]
    assert page_checks.earth_faults(built, found) == []
    # The count is of the project. A sheet that draws one of the two rails names it.
    block = "    with power(L1, L2, L3):\n"
    two = block + "        load(MTR1)\nwith Sheet('T'):\n" + block + "        load(MTR2)\n"
    built = build_text(tmp_path, head + two, "panel.py")[1]
    assert earth_names(package(built)) == [["PE"], ["PE2"]]
    # One earth rail in the project: neither mark names it.
    built = build_text(tmp_path, DEFECT_HEAD + rows, "panel.py")[1]
    found = package(built)
    assert earth_names(found) == [["", ""]]
    assert page_checks.earth_faults(built, found) == []


def probe_set() -> dict[str, Path | str]:
    """Return the probe drawings that the tests of the grid run over, by name.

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
    second = '\nMTR2 = Motor("MTR2").pin(Earth, PE)\nOL2 = Overload("OL2").spare("trip")'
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


def test_a_transformer_is_as_tall_as_its_lines_are_apart() -> None:
    assert symbols.symbol("transformer", 2).box.h == STYLE.line_gap


def test_tumbler_burner_loop_draws_its_parts_and_terminals(tumbler: BuiltProject) -> None:
    scene = ladder_sheet(tumbler, 9)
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
    # The returns of R4 and R3 end on TB3. Core 9 of cbl1 ends on GND, the ground of the machine.
    terminals = {"GND:1", "TB3:3", "TB3:6", "TB4:1", "TB4:2", "TB4:3", "TB4:4"}
    assert set(by_ref(scene, "terminal")) == terminals
    # A part drawn as a box with one pin prints its tag and its pin once, and then its description.
    said = text_in(by_ref(scene, "part")["R3.valve"])
    assert (said[0], " ".join(said[1:])) == ("R3:2", "Intermittent Burner Control")
    assert {"LS3:1", "LS3:2", "R3:2"} <= set(by_ref(scene, "point"))


def test_one_sheet_draws_the_inputs_and_the_outputs_of_plc1_as_two_boxes_and_v1_once() -> None:
    source = tumbler_with_one_plc_sheet()
    tumbler = ferrule.build(ferrule.record(TUMBLER, source=source))
    # The inputs X1 to X6 end six rows that follow each other, and the outputs Y1 to Y4
    # start four. Each run is one box, a span. The row of Y1 draws V1, which Y1 to Y4 share,
    # and the rows after it draw no name or line to it.
    (page,) = [p for p in package(tumbler).pages if p.label == "4"]
    found = page.placed.grid
    boxes = {g.parts: g.pins for g in found.glyphs if g.device == "PLC1"}
    assert boxes == {
        ("x[1]", "x[2]", "x[3]", "x[4]", "x[5]", "x[6]"): tuple(
            (f"X{n}", None) for n in range(1, 7)
        ),
        ("y[1]", "y[2]", "y[3]", "y[4]"): (("V1", "Y1"), (None, "Y2"), (None, "Y3"), (None, "Y4")),
    }
    v1 = [
        at for at, cell in found.cells.items() for p in cell.ports if p.pin == PinId("PLC1", "V1")
    ]
    assert len(v1) == 1
    # Each box prints the line to its figure once, under its last row.
    refs = Counter(
        e.at.glyph
        for e in page.placed.entries
        if e.layer == "references" and e.text and isinstance(e.at, AtSlot)
    )
    assert sorted(refs[i] for i, g in enumerate(found.glyphs) if g.device == "PLC1") == [1, 1]


def test_the_style_picks_the_set_that_says_which_parts_print_as_a_box(
    small: BuiltProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The flipped set draws a limit switch as a box, and a box prints no description.
    flipped = use_flipped(monkeypatch)
    number = small.sheets[0].number
    assert ">Door<" in svg(ladder_sheet(small, number))
    assert ">Door<" not in svg(ladder_sheet(small, number, flipped))
    (page,) = [p for p in package(small, flipped).pages if p.number == number]
    (ls1,) = [g for g in page.placed.grid.glyphs if g.kind == "part" and g.device == "LS1"]
    assert ls1.symbol is not None
    assert boxed(ls1.symbol, flipped)
