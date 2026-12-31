"""The drawing of a cable that a sheet's `show=` lists (`ferrule.cablesheet`).

`read()` reads each cable back from the drawn shapes, as a person does. It follows the line under
the marking of a core to the open circles at its ends, and reads the name beside each circle and
the number over the line. The tests compare what it reads with the wires of the build.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from itertools import pairwise
from math import cos, radians, sin
from pathlib import Path

import pytest
from test_build import TUMBLER, build_all
from test_striptable import WAYS, codes, faults, texts
from test_text_room import printed as restyled
from ways import STYLES
from ways import WAYS as WAY_STYLES

from ferrule import fonts, symbols
from ferrule.built import BuiltProject
from ferrule.ends import Ends, other_end
from ferrule.grid.page import Package, draw, package
from ferrule.ids import CoreId
from ferrule.labels import LABELS, CoreTexts
from ferrule.scene import Arc, Box, Circle, Group, Item, Line, Text, struck
from ferrule.style import STYLE, Style
from ferrule.symbols import capsule, spread

PANEL = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import *

class Flex(Cable):
    part = "FLEX-4"; maker = "Shop"; gauge = "16 AWG"
    cores = (1, 2, 3, "GNYE"); colors = ("BK", "BK", "BK", "GNYE")

Project("Cables")
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
PANEL, FIELD, DOOR = Location("Panel"), Location("Field"), Location("Door")
with PANEL:
    P, M = Rail.supply("P", neutral="M", volts="24vdc")
    PE = Rail.earth("PE")
    TB1 = Strip("TB1", T=Terminals(20, wires=4))
    R1, R2, R3, R4 = (ControlRelay(f"R{{n}}").spare("contact") for n in range(1, 5))
with FIELD:
    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")
    PX1 = Sensor("PX1")
    MTR1 = Motor("MTR1")
with DOOR:
    PB1 = Pushbutton("PB1", contacts="NO")
W1 = Cable("W1", "Limit switches", cores=12, colors=["BK", "WH", "RD", "GN", "BN", "BU"] * 2, ends=(PANEL, FIELD))
W2 = Flex("W2", "Conveyor motor", ends=(PANEL, FIELD))
W3 = Cable("W3", cores=["BN", "BU", "BK", "GNYE"], ends=(PANEL, FIELD), shield=PANEL)
W4 = Cable("W4", cores=1, ends=(PANEL, FIELD))
W5 = Cable("W5", cores={long}, ends=(FIELD, PANEL))
W6 = Cable("W6", ends=(PANEL, FIELD))
PX1.pin(Return, W3.BU)
W1.spare(11, 12, note="cut")
R1.pin(Return, M); R2.pin(Return, M); R3.pin(Return, M); R4.pin(Return, M)
with Sheet("Rows"{rows}):
    with power(P): feed(TB1[1])
    with power(TB1[1], ret=M):
        with wire(W1[1]):
            with wire(LS1.no("11"), W1[2]): load(R1)
            with wire(LS2.no("12"), W1[3]): load(R2)
        with wire(W3.BN, PX1("15"), W3.BK): load(R3)
        with wire(W1[4], PB1("14"), W1[5]): load(R4)
    with power(M): feed(W3.BU)
    with power(L1, L2, L3), wire(W2[1, 2, 3]): load(MTR1)
    with power(PE), wire(W2.GNYE): feed(MTR1.earth)
{last}
"""

SHOWN = 'with Sheet("Cables", show=[W1, W2, W3, W4, W5, W6]): ...'


def panel(folder: Path, rows: str = "", last: str = SHOWN, long: int = 4) -> BuiltProject:
    _, built = build_all(folder, PANEL.format(rows=rows, last=last, long=long))
    assert not built.errors, built.errors
    return built


@dataclass
class Read:
    """One cable, read from every page that draws a part of it.

    `cores` holds the text of each core in the order that they stand. `left` and `right` hold the
    names at the ends of each, `numbers` its wire number, `says` the words at an end with no circle, and
    `refs` its references.
    """

    pages: list[str] = field(default_factory=list)
    heads: list[list[str]] = field(default_factory=list)
    captions: list[str] = field(default_factory=list)
    cores: list[str] = field(default_factory=list)
    left: dict[str, list[str]] = field(default_factory=dict)
    right: dict[str, list[str]] = field(default_factory=dict)
    numbers: dict[str, str] = field(default_factory=dict)
    says: dict[str, list[str]] = field(default_factory=dict)
    refs: dict[str, list[str]] = field(default_factory=dict)
    dashed: bool = False


def on(line: Line, x: float, y: float) -> bool:
    """Say whether (x, y) is on the upright or level *line*."""
    return (
        min(line.x1, line.x2) - 1e-6 <= x <= max(line.x1, line.x2) + 1e-6
        and min(line.y1, line.y2) - 1e-6 <= y <= max(line.y1, line.y2) + 1e-6
    )


def meet(a: Line, b: Line) -> bool:
    ends = [(a, b.x1, b.y1), (a, b.x2, b.y2), (b, a.x1, a.y1), (b, a.x2, a.y2)]
    return any(on(line, x, y) for line, x, y in ends)


def oval_of(group: Group) -> list[Line | Arc]:
    """Return the strokes of the oval of *group*."""
    return [i for i in group.items if isinstance(i, Line | Arc) and i.role in ("detail", "link")]


def read(found: Package, tag: str) -> Read:
    """Read cable *tag* from the shapes on the pages of *found*."""
    cable = Read()
    for page in found.pages:
        for group in page.tables:
            if group.data != (("cable", tag),):
                continue
            style = page.placed.style
            cable.pages.append(page.label)
            words = texts(group)
            cable.heads.append([t.text for t in words if t.role in ("tag", "description")])
            cable.captions = [t.text for t in words if t.role == "caption"]
            strokes = oval_of(group)
            cable.dashed = any(s.role == "link" for s in strokes)
            if not strokes:
                continue
            arcs = [s for s in strokes if isinstance(s, Arc)]
            low, high = min(a.cx - a.r for a in arcs), max(a.cx + a.r for a in arcs)
            lines = [i for i in group.items if isinstance(i, Line) and i.role == "line"]
            rings = [i for i in group.items if isinstance(i, Circle) and not i.fill]
            for mark in words:
                box = fonts.box(mark, style)
                if mark.role != "pin" or not low < box.x < high:
                    continue
                # The line of the core is the first one under its text.
                own = [
                    min(
                        (i for i in lines if i.y1 == i.y2 > mark.y and i.x1 < box.x < i.x2),
                        key=lambda i: i.y1,
                    )
                ]
                while more := [i for i in lines if i not in own and any(meet(i, o) for o in own)]:
                    own += more
                y = own[0].y1
                core = mark.text
                assert core not in cable.cores
                cable.cores.append(core)
                for side, way in ((cable.left, -1), (cable.right, 1)):
                    side[core] = []
                    for ring in rings:
                        if not any(on(o, ring.cx - way * ring.r, ring.cy) for o in own):
                            continue
                        if (ring.cx < low) == (way < 0):
                            (name,) = [
                                t.text
                                for t in words
                                if t.role == "rail"
                                and abs(t.y - ring.cy) < 4
                                and 0 < (t.x - ring.cx) * way < 8
                            ]
                            side[core].append(name)
                level = [t for t in words if y - 12 < t.y < y + 4]
                cable.numbers[core] = " ".join(t.text for t in level if t.role == "number")
                cable.says[core] = [t.text for t in level if t.role == "pin" and t is not mark]
                cable.refs[core] = re.findall(
                    r"\([^)]*\)", " ".join(t.text for t in level if t.role == "xref")
                )
    return cable


def assert_as_built(built: BuiltProject, found: Package, tag: str) -> Read:
    """Check that the drawing of cable *tag* has each wire of the build on the core that it ends at."""
    drawn, ends = read(found, tag), Ends(built)
    cable = ends.cables[tag]
    assert drawn.cores == [" ".join(cable.printed(core)) for core in cable.cores]
    for core, text in zip(cable.cores, drawn.cores, strict=True):
        node = CoreId(tag, core)
        wires = ends.wires_at(node)
        names = [re.sub(r" \(.*\)", "", n) for n in (*drawn.left[text], *drawn.right[text])]
        assert sorted(names) == sorted(str(other_end(w, node)) for w in wires), core
        assert set(drawn.numbers[text].split()) == {w.number for w in wires if w.number}, core
        assert bool(drawn.refs[text]) == bool(wires), core
        assert any(says.startswith("spare") for says in drawn.says[text]) == (not wires), core
        for side, name in zip((drawn.left, drawn.right), cable.ends or (), strict=True):
            for w in wires:
                far = other_end(w, node)
                if ends.location(far) == name:
                    assert str(far) in side[text]
    return drawn


@pytest.mark.parametrize("way", WAYS)
def test_each_drawn_cable_has_the_wires_of_the_build_on_every_paper(
    tmp_path: Path, way: str
) -> None:
    built = panel(tmp_path, long=40)
    found = package(built, WAYS[way])
    assert [fault for page in found.pages for fault in faults(built, page)] == []
    for tag in ("W1", "W2", "W3", "W4", "W5"):
        assert_as_built(built, found, tag)
    assert read(found, "W6").heads == [["W6"]]
    assert "page-crowded" not in codes(found)


def test_the_far_ends_stand_under_their_locations(tmp_path: Path) -> None:
    built = panel(tmp_path)
    found = package(built)
    w1 = assert_as_built(built, found, "W1")
    assert w1.captions == ["Panel", "Field", "DRAWN AT"]
    # Two switches start from core 1. The pushbutton is at neither end of the cable.
    assert w1.left["1 BK"] == ["TB1:1"]
    assert w1.right["1 BK"] == ["LS1:13", "LS2:13"]
    assert (w1.left["4 GN"], w1.right["4 GN"]) == (["TB1:1"], ["PB1:13 (Door)"])
    assert (w1.left["5 BN"], w1.right["5 BN"]) == (["R4:A1"], ["PB1:14 (Door)"])
    # The incoming lines are in no location that the build knows.
    w2 = assert_as_built(built, found, "W2")
    assert (w2.left["1 BK"], w2.right["1 BK"]) == (["L1"], ["MTR1:T1"])
    assert w2.cores[-1] == "GNYE"


def test_the_head_says_what_the_cable_is(tmp_path: Path) -> None:
    built = panel(tmp_path)
    found = package(built)
    assert read(found, "W1").heads == [["W1", "Limit switches", "12 cores"]]
    assert read(found, "W2").heads == [["W2", "Conveyor motor", "4 cores, 16 AWG", "Shop FLEX-4"]]
    shielded = read(found, "W3")
    assert shielded.heads == [["W3", "4 cores", "shield grounded at Panel"]]
    assert (shielded.dashed, read(found, "W1").dashed) == (True, False)
    assert read(found, "W4").heads == [["W4", "1 core"]]
    words = [t.text for page in found.pages for group in page.tables for t in texts(group)]
    assert words.count("no cores declared") == 1


def test_a_spare_core_prints_its_note_and_a_core_with_one_wire_says_so(tmp_path: Path) -> None:
    built = panel(tmp_path)
    w1 = read(package(built), "W1")
    assert w1.says["10 GN"] == ["spare"]
    assert (w1.says["11 BN"], w1.says["12 BU"]) == (["spare, cut"], ["spare, cut"])
    text = PANEL.format(rows="", last=SHOWN, long=4)
    _, built = build_all(tmp_path, text.replace("power(M): feed(W3.BU)", "power(M): feed(W3.GNYE)"))
    w3 = assert_as_built(built, package(built), "W3")
    # Core BU has the wire of the sensor only, and core GNYE the wire from the rail only.
    assert (w3.left["BU"], w3.right["BU"], w3.says["BU"]) == ([], ["PX1:BU"], ["no wire"])
    assert (w3.left["GNYE"], w3.right["GNYE"], w3.says["GNYE"]) == (["M"], [], ["no wire"])


def test_drawn_at_names_each_place_of_a_core(tmp_path: Path) -> None:
    built = panel(tmp_path)
    found = package(built)
    refs = read(found, "W3").refs
    shown = found.page("3")
    assert {shown.cited[ref] for each in refs.values() for ref in each} == {"2"}
    assert refs["GNYE"] == []
    links = [i for i in draw(built, shown).items if isinstance(i, Group) and i.href]
    cited = [t for group in shown.tables for t in texts(group) if t.role == "xref"]
    assert len(links) == sum(t.text.count("(") for t in cited) > 0


def test_a_long_cable_breaks_between_two_cores(tmp_path: Path) -> None:
    built = panel(tmp_path, long=100)
    found = package(built)
    w5 = assert_as_built(built, found, "W5")
    assert len(w5.heads) > 1
    assert [head[0] for head in w5.heads] == ["W5"] + ["W5 (continued)"] * (len(w5.heads) - 1)
    # Each part has an oval that is closed around its own cores.
    for page in found.pages:
        for group in page.tables:
            if group.data == (("cable", "W5"),):
                assert len([s for s in oval_of(group) if isinstance(s, Arc)]) == 2


@pytest.mark.parametrize("preset", STYLES)
def test_cables_and_strips_stand_in_the_order_of_the_list(tmp_path: Path, preset: str) -> None:
    built = panel(tmp_path, rows=", show=[W2, TB1, W1]", last="")
    found = package(built, STYLES[preset])
    assert [page.label for page in found.pages] == ["2", "2.1"]
    assert found.page("2").tables == ()
    shown = found.page("2.1")
    assert [group.data for group in shown.tables] == [
        (("cable", "W2"),),
        (("strip", "TB1"),),
        (("cable", "W1"),),
    ]
    assert faults(built, shown) == []
    assert codes(found) == []


def test_the_ovals_of_a_sheet_are_in_line(tmp_path: Path) -> None:
    built = panel(tmp_path)
    (page,) = [page for page in package(built).pages if page.number == 3]
    columns: dict[float, int] = {}
    for group in page.tables:
        (tag,) = [t for t in texts(group) if t.role == "tag"]
        columns[round(tag.x, 6)] = columns.get(round(tag.x, 6), 0) + 1
    assert len(columns) < len(page.tables) / 2


def test_a_drawn_cable_takes_only_its_spare_cores_off_the_other_pages(tmp_path: Path) -> None:
    """Without the spare cores, the page of the rows is the same with the `show=` and without it."""

    def rows(last: str, draw_spares: bool) -> tuple[list[Item], set[str | None]]:
        built = panel(tmp_path, last=last)
        page = package(built, replace(STYLE, draw_spares=draw_spares)).page("2")
        items = draw(built, page).items
        spared = {glyph.device for glyph in page.placed.grid.glyphs if glyph.spares}
        kept = [i for i in items if not (isinstance(i, Group) and i.classes == ("border",))]
        return kept, spared

    assert rows(SHOWN, False) == rows("", False)
    assert rows("", True)[1] >= {"W1"}
    assert rows(SHOWN, True)[1] == set()


def test_a_link_is_one_line_between_its_ports(tmp_path: Path) -> None:
    text = """\
from ferrule import *
from ferrule.hardware.generic import *
Project("Link")
with Location("Main"): A = HMI("A").spare()
with Location("Door"): B = HMI("B").spare()
E1 = Cable("E1", "Cat6 patch", ends=(A.ethernet, B.ethernet))
with Sheet("Cables", show=[E1]): ...
"""
    _, built = build_all(tmp_path, text)
    found = package(built)
    page = found.pages[0]
    (group,) = page.tables
    assert [t.text for t in texts(group)] == [
        "E1", "Cat6 patch", "Main", "Door", "A.ethernet", "B.ethernet",
    ]  # fmt: skip
    assert len([i for i in group.items if isinstance(i, Line)]) == 1
    assert oval_of(group) == []
    assert faults(built, page) == []


def test_the_cables_of_tumbler_have_what_sheet_9_of_the_pdf_prints(tmp_path: Path) -> None:
    """Sheet 9 gives the color of each core, what is at the panel, and what is on the machine.

    README.md: core 5 is wire 26, LS1 and LS2 have other tags on sheet 9, and GND is the name that
    the transcription gives to the ground of the machine. Cores 3 and 4 end at the terminal module
    of the box, ZL1, which the PDF leaves out.
    """
    _, built = build_all(tmp_path, TUMBLER.read_text("utf-8"))
    found = package(built)
    one, two = (assert_as_built(built, found, tag) for tag in ("cbl1", "cbl2"))
    assert one.captions == ["MainPanel", "Tumbler", "DRAWN AT"]
    assert one.cores == [*(f"{n} BK" for n in range(1, 9)), "9 GN"]
    assert list(one.numbers.values()) == ["24vdc", "24vac-B", "1", "2", "26", "", "", "", "PE"]
    assert [one.right[core] for core in one.cores[:5]] == [
        ["FU1:1L1"], ["R3:A2"], ["LS1:2"], ["LS2:2"], ["TS2:1"],
    ]  # fmt: skip
    assert [one.left[core] for core in one.cores[2:4]] == [["ZL1:X1"], ["ZL1:X2"]]
    assert (one.left["9 GN"], one.right["9 GN"]) == (["PE"], ["GND:1"])
    assert two.captions == ["MainPanel", "HMIPanel", "DRAWN AT"]
    assert two.numbers == {"1 BK": "24vdc", "2 WH": "0vdc", "3 RD": "16", "4 GN": "PE"}
    assert [two.left[core] for core in two.cores[2:]] == [["R5-8:12"], ["PE"]]
    assert [two.right[core] for core in two.cores] == [["TB5:1"], ["TB5:2"], ["TB5:4"], ["TB5:PE1"]]


def test_the_place_of_a_port_is_that_of_its_device(tmp_path: Path) -> None:
    """The tag A.1 has a point, and another device has the tag A."""
    text = """\
from ferrule import *
from ferrule.hardware.generic import *
Project("Link")
with Location("Main"): A = HMI("A.1").spare()
with Location("Door"): B = HMI("B").spare()
with Location("Field"): C = HMI("A").spare()
E1 = Cable("E1", ends=(A.ethernet, B.ethernet))
with Sheet("Cables", show=[E1]): ...
"""
    _, built = build_all(tmp_path, text)
    (group,) = package(built).pages[0].tables
    assert [t.text for t in texts(group) if t.role == "caption"] == ["Main", "Door"]


def test_a_strip_is_drawn_when_a_cable_has_its_tag(tmp_path: Path) -> None:
    text = """\
from ferrule import *
from ferrule.hardware.generic import *
Project("One tag")
A, B = Location("A"), Location("B")
P, M = Rail.supply("P", neutral="M", volts="24vdc")
with A: S1 = Strip("X1", T=Terminals(2))
with B: H1 = Horn("H1")
W1 = Cable("X1", cores=2, ends=(A, B))
with Sheet("Rows"):
    with power(P, ret=M), wire(W1[1]): load(H1)
with Sheet("Shown", show=[S1]): ...
"""
    _, built = build_all(tmp_path, text)
    assert "duplicate-tag" in [f.code for f in built.findings]
    (group,) = package(built).pages[-1].tables
    assert group.classes == ("strip",)


SIDES = """\
from ferrule import *
from ferrule.hardware.generic import *
Project("Sides")
PANEL, FIELD, DOOR = Location("Panel"), Location("Field"), Location("Door")
L, N = Rail.supply("L", neutral="N", volts="120vac")
with PANEL:
    P, M = Rail.supply("P", neutral="M", volts="24vdc")
    PE = Rail.earth("PE")
with FIELD:
    GND = Rail.earth("GND")
    H1, H2 = Horn("H1"), Horn("H2")
with PANEL:
    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")
    H3 = Horn("H3")
    TB1 = Strip("TB1", X=Terminals(1))
with DOOR:
    PB1 = Pushbutton("PB1", contacts="NO")
    LS3, LS4 = LimitSwitch("LS3"), LimitSwitch("LS4")
W1, W2, W3 = (Cable(f"W{{n}}", cores=2, ends={ends}) for n in (1, 2, 3))
with Sheet("Rows"):
{rows}
with Sheet("Cables", show=[W1, W2, W3]): ...
"""
UNKNOWN = "(side not known)"


JOINED = {"W1:1": (["LS1:14"], ["H1:A1", "W1:2"]), "W1:2": (["LS2:14"], ["W1:1"])}
SETTLED = {
    "three cables in one row": (
        "    with power(P, ret=M), wire(W1[1], W2[1], W3[1]): load(H1)",
        {
            "W1:1": (["P"], ["W2:1"]),
            "W2:1": (["W3:1"], ["W1:1"]),
            "W3:1": (["W2:1"], ["H1:A1"]),
        },
    ),
    "the load settles two cables": (
        "    with power(L, ret=N), wire(W1[1], W2[1]): load(H1)",
        {"W1:1": (["W2:1"], ["L"]), "W2:1": (["W1:1"], ["H1:A1"])},
    ),
    "the other end of a load": (
        "    with power(L, ret=N), wire(W1[1]): load(H1)",
        {"W1:1": (["L"], ["H1:A1"])},
    ),
    "a ground at each end": (
        "    with power(PE), wire(W1[1]): feed(GND)",
        {"W1:1": (["PE"], ["GND"])},
    ),
    "two cores of one cable in one row": (
        "    with power(P), wire(W1[1], W1[2]): feed(TB1[1])",
        {"W1:1": (["P"], ["W1:2"]), "W1:2": (["TB1:1"], ["W1:1"])},
    ),
    "a core that the row leaves for two locations": (
        "    with power(P, ret=M), wire(W1[1]):\n"
        "        load(H1)\n"
        "        with wire(PB1): load(H2)",
        {"W1:1": (["P"], ["H1:A1", "PB1:13 (Door)"])},
    ),
    "a return": (
        "    with power(P, ret=W1[2]), wire(W1[1]): load(H1)\n    with power(N): feed(W1[2])",
        {"W1:1": (["P"], ["H1:A1"]), "W1:2": (["N"], ["H1:A2"])},
    ),
    "both parts in one location": (
        "    with power(P, ret=M), wire(W1[1], LS1.no): load(H1)",
        {"W1:1": (["P", "LS1:13"], [])},
    ),
    "an Or of two cores after switches in the panel": (
        "    with power(P, ret=M), wire(Or(And(LS1.no, W1[1]), And(LS2.no, W1[2]))): load(H1)",
        JOINED,
    ),
    "an Or of two cores after switches in a third location": (
        "    with power(L, ret=N), wire(Or(And(LS3.no, W1[1]), And(LS4.no, W1[2]))): load(H1)",
        {
            "W1:1": (["LS3:14 (Door)"], ["H1:A1", "W1:2"]),
            "W1:2": (["LS4:14 (Door)"], ["W1:1"]),
        },
    ),
    "an Or of the cores of two cables after switches in a third location": (
        "    with power(L, ret=N), wire(Or(And(LS3.no, W1[1]), And(LS4.no, W2[1]))): load(H1)",
        {
            "W1:1": (["LS3:14 (Door)"], ["H1:A1", "W2:1"]),
            "W2:1": (["LS4:14 (Door)"], ["W1:1"]),
        },
    ),
    "an Or of two cores alone": (
        "    with power(L, ret=N), wire(Or(W1[1], W1[2])): load(H1)",
        {"W1:1": (["L"], ["H1:A1", "W1:2"]), "W1:2": (["L"], ["W1:1"])},
    ),
    "an Or of the cores of two cables alone": (
        "    with power(L, ret=N), wire(Or(W1[1], W2[1])): load(H1)",
        {"W1:1": (["L"], ["H1:A1", "W2:1"]), "W2:1": (["L"], ["W1:1"])},
    ),
}
"""Rows, and what the drawing says is at the panel and in the field on each core."""


@pytest.mark.parametrize("turned", [False, True], ids=["Panel first", "Field first"])
@pytest.mark.parametrize(("rows", "expected"), SETTLED.values(), ids=SETTLED)
def test_a_row_settles_the_side_of_an_end_with_no_location(
    tmp_path: Path, rows: str, expected: dict[str, tuple[list[str], list[str]]], turned: bool
) -> None:
    ends = "(FIELD, PANEL)" if turned else "(PANEL, FIELD)"
    _, built = build_all(tmp_path, SIDES.format(ends=ends, rows=rows))
    found = package(built)
    for name, (panel_end, field_end) in expected.items():
        tag, _, core = name.partition(":")
        cable = assert_as_built(built, found, tag)
        near, far = (cable.right, cable.left) if turned else (cable.left, cable.right)
        assert (sorted(near[core]), sorted(far[core])) == (sorted(panel_end), sorted(field_end))
        assert cable.says[core] == ([] if panel_end and field_end else ["no wire"]), name


NOT_SETTLED = {
    "one wire": (
        "    with power(L): feed(W1[1])",
        [[f"L {UNKNOWN}"], []],
    ),
    "a third location": (
        "    with power(L, ret=N), wire(W1[1], PB1): load(H1)",
        [[f"L {UNKNOWN}"], ["PB1:13 (Door, side not known)"]],
    ),
    "two feeds": (
        "    with power(TB1[1]): feed(W1[1])\n    with power(L): feed(W1[1])",
        [["TB1:1", f"L {UNKNOWN}"], []],
    ),
    "two feeds from the core": (
        "    with power(W1[1]): feed(TB1[1])\n    with power(W1[1], ret=M), wire(PB1): load(H1)",
        [["TB1:1", "PB1:13 (Door, side not known)"], []],
    ),
    "a .pin() at the core": (
        "    with power(N): feed(W1[1])\nH2.pin(Return, W1[1])",
        [["H2:A2"], [f"N {UNKNOWN}"]],
    ),
    "a core with both ends in the panel, and a join": (
        "    with power(L, ret=N), wire(Or(And(LS1.no, W1[1]), And(LS2.no, W1[2]))): load(H3)",
        [["H3:A1", "LS1:14", f"W1:2 {UNKNOWN}"], []],
    ),
    "a core with both ends in the panel, and the door": (
        "    with power(P, ret=M), wire(W1[1]):\n        load(H3)\n"
        "        with wire(PB1): load(H1)",
        [["H3:A1", "P", "PB1:13 (Door, side not known)"], []],
    ),
    "a core with both ends in the panel, and a second cable": (
        "    with power(P, ret=M), wire(W1[1]):\n        load(H3)\n"
        "        with wire(W2[1], PB1): load(H1)",
        [["H3:A1", "P", f"W2:1 {UNKNOWN}"], []],
    ),
    "a core that the row leaves for both ends": (
        "    with power(L, ret=N), wire(W1[1]):\n        load(H1)\n"
        "        with wire(LS1.no): load(H2)",
        None,
    ),
}
"""Rows, and the far ends of core 1 of W1 at each side, whichever side that is."""


@pytest.mark.parametrize("ends", ["(PANEL, FIELD)", "(FIELD, PANEL)"])
@pytest.mark.parametrize(("rows", "sides"), NOT_SETTLED.values(), ids=NOT_SETTLED)
def test_an_end_that_nothing_settles_says_that_its_side_is_not_known(
    tmp_path: Path, ends: str, rows: str, sides: list[list[str]] | None
) -> None:
    _, built = build_all(tmp_path, SIDES.format(ends=ends, rows=rows))
    cable = assert_as_built(built, package(built), "W1")
    drawn = [cable.left["1"], cable.right["1"]]
    if sides is None:
        assert sorted(n for side in drawn for n in side) == ["H1:A1", f"L {UNKNOWN}", "LS1:13"]
        return
    assert sorted(drawn) == sorted(sides)
    assert cable.says["1"] == ([] if all(drawn) else [f"no wire {UNKNOWN}"])


def test_a_core_that_bonds_two_grounds_has_the_name_of_each_over_its_half(tmp_path: Path) -> None:
    rows = "    with power(PE), wire(W1[1]): feed(GND)"
    _, built = build_all(tmp_path, SIDES.format(ends="(PANEL, FIELD)", rows=rows))
    group = next(g for g in package(built).pages[-1].tables if g.data == (("cable", "W1"),))
    arcs = [s for s in oval_of(group) if isinstance(s, Arc)]
    numbers = [t for t in texts(group) if t.role == "number"]
    assert [(t.text, t.x < arcs[0].cx) for t in numbers] == [("PE", True), ("GND", False)]


def test_a_cable_that_is_too_wide_gets_a_warning_and_prints_its_name(tmp_path: Path) -> None:
    text = PANEL.format(rows="", last=SHOWN, long=4)
    _, built = build_all(tmp_path, text.replace('Location("Field")', f'Location("{"Field" * 40}")'))
    found = package(built, WAYS["us letter portrait"])
    crowded = [f for f in found.findings if "is too wide for the sheet" in f.message]
    assert [f.code for f in crowded] == ["page-crowded"] * 5
    assert "the drawing of W1 is too wide for the sheet" in crowded[0].message
    words = [t.text for page in found.pages for group in page.tables for t in texts(group)]
    assert words.count("too wide for this page") == 5


# ── The oval ──────────────────────────────────────────────────────────

MARKINGS: dict[str, list[tuple[str, ...]]] = {
    "one number": [("1",)],
    "one color": [("GNYE",)],
    "colors": [("BN",), ("BU",), ("BK/WH",)],
    "a green and yellow core first and last": [("GNYE",), ("BK",), ("GNYE",)],
    "numbers and colors": [("1", "BK"), ("2", "WH"), ("12", "BK/WH")],
    "a color alone among pairs": [("1", "BK"), ("2", "BK"), ("GNYE",)],
    "a long marking": [("X12-PIN-4", "BK/WH/RD")] * 2,
    "one long name": [("SIGNAL_FROM_TANK_LEVEL",)],
    # On an upright page, only the first text stands at the first end of the oval.
    "a motor cable": [("1",), ("2",), ("3",), ("GNYE",)],
    "a long last color": [("1", "BK"), ("2", "BK"), ("3", "BK"), ("4", "BK/WH")],
}


def laid_out(
    printed: list[tuple[str, ...]], style: Style
) -> tuple[list[float], list[Box], CoreTexts]:
    """Return the lines of the cores, the ink of their texts and the texts, as if the lines ran to the right.

    On an upright page the lines stand far enough apart for the widest text.
    """
    labels = LABELS[style.circuits]
    cores = labels.cores(printed, style)
    pitch = max(2.5 * style.grid, max(cores.before) + 2 * style.line_clear)
    lines = [n * pitch for n in range(len(printed))]
    inks = []
    for n, y in enumerate(lines):
        x0, x1, y0, y1 = labels.flow.spans(fonts.ink(cores.text(n, *labels.flow.xy(0, y)), style))
        inks.append(Box(x0, y0, x1 - x0, y1 - y0))
    return lines, inks, cores


@pytest.mark.parametrize("name", MARKINGS)
@pytest.mark.parametrize("preset", [*WAY_STYLES, "plain"])
def test_the_texts_of_the_cores_stand_in_the_middle_of_the_oval_clear_of_it(
    name: str, preset: str
) -> None:
    style: Style = WAY_STYLES.get(preset, Style())
    lines, inks, cores = laid_out(MARKINGS[name], style)
    oval = capsule(0, lines, cores, False, style)
    room = style.sizes.capsule_room
    arcs = [s for s in oval if isinstance(s, Arc)]
    xs = [x for arc in arcs for x, _ in turns(arc)]
    left, right = min(xs), max(xs)
    whole = symbols.ink(oval, style)
    top, foot = whole.y, whole.y + whole.h
    # The same room at each side, and the same before the first text and past the last line.
    assert min(i.x for i in inks) - left == pytest.approx(room)
    assert right - max(i.x + i.w for i in inks) == pytest.approx(room)
    assert min(i.y for i in inks) - top == pytest.approx(foot - lines[-1])
    # A long marking makes the oval no higher. One that is all ends is up to a twentieth higher.
    assert foot - lines[-1] <= 1.1 * style.sizes.capsule_rise
    # No text comes near the curve, and each stands over its own line and clear of the one before.
    # The curve is nearest to the corner of a text, and comes no nearer than the text gap.
    near = style.pin_gap - 1e-6
    for n, ink in enumerate(inks):
        assert not struck(oval, Box(ink.x - near, ink.y - near, ink.w + 2 * near, ink.h + near))
        assert ink.y + ink.h <= lines[n] - style.pin_gap
        assert n == 0 or ink.y > lines[n - 1] + style.pin_gap
    # The oval is closed.
    sides = [s for s in oval if isinstance(s, Line)]
    places = [p for s in sides for p in ((s.x1, s.y1), (s.x2, s.y2))]
    places += [p for arc in arcs for p in turns(arc)]
    places = sorted((round(x, 6) + 0.0, round(y, 6) + 0.0) for x, y in places)
    assert all(a == b for a, b in zip(places[::2], places[1::2], strict=True))


@pytest.mark.parametrize("preset", WAY_STYLES)
@pytest.mark.parametrize("name", MARKINGS)
def test_the_oval_stays_clear_of_its_texts_in_a_style_with_a_wide_gap(
    name: str, preset: str
) -> None:
    """The gap leaves less room at the sides, so the ends are less round. They reach about as far."""
    style = restyled(WAY_STYLES[preset], gap=3 * WAY_STYLES[preset].text.gap)
    lines, inks, cores = laid_out(MARKINGS[name], style)
    oval = capsule(0, lines, cores, False, style)
    assert symbols.ink(oval, style).y >= inks[0].y - 1.5 * style.sizes.capsule_rise
    near = style.pin_gap - 1e-6
    for ink in inks:
        assert not struck(oval, Box(ink.x - near, ink.y - near, ink.w + 2 * near, ink.h + near))


@pytest.mark.parametrize("preset", WAY_STYLES)
@pytest.mark.parametrize("name", MARKINGS)
def test_the_oval_on_a_page_of_rows_has_the_same_room_on_every_side(name: str, preset: str) -> None:
    """The symbol that a page draws is turned with the page. It is read here from its shapes and slots."""
    style = WAY_STYLES[preset]
    printed = MARKINGS[name]
    lines, _, _ = laid_out(printed, style)
    cable = spread("cable", tuple(lines), style, style.labels, tuple(printed))
    spans = LABELS[style.circuits].flow.spans
    x0, x1, y0, y1 = spans(symbols.ink([s for s in cable.shapes if isinstance(s, Arc)], style))
    inks = [
        spans(fonts.ink(Text(s.x, s.y, " ".join(printed[s.line]), "pin", s.anchor, s.angle), style))
        for s in cable.slots
        if s.name == "pin"
    ]
    assert len(inks) == len(printed)
    room = pytest.approx(style.sizes.capsule_room, abs=1e-6)
    assert min(i[0] for i in inks) - x0 == room
    assert x1 - max(i[1] for i in inks) == room
    assert min(i[2] for i in inks) - y0 == pytest.approx(y1 - lines[-1], abs=1e-6)


def turns(arc: Arc) -> list[tuple[float, float]]:
    """Return the two ends of *arc*."""
    ways = (radians(arc.start), radians(arc.end))
    return [(arc.cx + arc.r * cos(a), arc.cy + arc.r * sin(a)) for a in ways]


@pytest.mark.parametrize("preset", WAY_STYLES)
def test_the_ends_of_an_oval_over_several_cores_are_half_circles(preset: str) -> None:
    style = WAY_STYLES[preset]
    lines, _, cores = laid_out([("BN",), ("BU",), ("BK",)], style)
    arcs = [s for s in capsule(0, lines, cores, False, style) if isinstance(s, Arc)]
    half = cores.half + style.sizes.capsule_room
    assert {round(arc.r, 6) for arc in arcs if arc.cx == 0} == {round(half, 6)}


def test_a_number_and_a_color_read_as_two_columns() -> None:
    style = STYLES["us"]
    printed = [("1", "BK"), ("12", "BK/WH"), ("GNYE",)]
    cores = LABELS[style.circuits].cores(printed, style)
    ends, starts = [], []
    for n, each in enumerate(printed):
        text = cores.text(n, 0, 0)
        color = text.text.rindex(each[-1])
        starts.append(fonts.piece_box(text, color, len(text.text), style).x)
        if len(each) > 1:
            number = fonts.piece_box(text, 0, len(each[0]), style)
            ends.append(number.x + number.w)
    assert all(a == pytest.approx(b) for a, b in pairwise(ends))
    assert all(a == pytest.approx(b) for a, b in pairwise(starts))
    assert starts[0] - ends[0] == pytest.approx(fonts.space("pin", style))
