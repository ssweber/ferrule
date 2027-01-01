"""A box stands around each run of devices in one location outside the panel.

`page_checks.location_faults()` holds the rule: each device outside the
panel stands in the box of its own location, and nothing else does. It reads
the drawn boxes and the locations of the build, and not the areas that
`ferrule.grid.locations` finds. The first tests run it over the composed
drawings, with their devices spread over the panel and other locations by
`scattered()`, in each pattern of `SPREADS`. The others draw one small panel
for each case.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from itertools import accumulate, cycle, product
from pathlib import Path
from typing import Any

import page_checks
import pytest
from crossed import cross
from test_label_room import COMPOSED, build
from ways import STYLES, WAYS

import ferrule
import ferrule.grid.layers
from ferrule import fonts, symbols
from ferrule.built import BuiltProject
from ferrule.grid.cells import Grid
from ferrule.grid.layers import (
    AtBox,
    AtComment,
    AtLead,
    AtList,
    AtRoom,
    AtSlot,
    AtWire,
    Entry,
    OnGlyph,
)
from ferrule.grid.locations import areas
from ferrule.grid.overlaps import overlaps
from ferrule.grid.page import Package, Page, draw, package
from ferrule.grid.place import _fitting, _Placer, _spaced, place
from ferrule.grid.placed import Placed, Put
from ferrule.grid.sheet import Fitter
from ferrule.scene import Box, Polyline, Scene, Text
from ferrule.strokes import dashes
from ferrule.style import PAPERS, PRESETS, STYLE, Pen, Style
from ferrule.svg import svg

# What `package()` gives `place()` for a page: its grid, its entries, the style and the room.
PlaceCall = tuple[Grid, tuple[Entry, ...], Style, Box | None]

# Runs of one location, of two locations in one row, and a stack of rows. The name of
# the field location is wider than most symbols.
SHOP = """
from ferrule import *
from ferrule.hardware.generic import *
with Location("Panel"):
    P, N = Rail.supply("24vdc", "0vdc")
    TB1 = Strip("TB1", T=Terminals(1))
    R1 = ControlRelay("R1", "Run")
    R2 = ControlRelay("R2", "Fault")
    R3 = ControlRelay("R3", "Ready")
with Location("Door"):
    PB1 = Pushbutton("PB1", "Stop", contacts="NC")
    PB2 = Pushbutton("PB2", "Start", contacts="NO")
    PL1 = PilotLight("PL1", "Ready", color="green")
    PL2 = PilotLight("PL2", "Fault", color="red")
with Location("Conveyor drive end"):
    LS1 = LimitSwitch("LS1", "Guard closed")
    LS2 = LimitSwitch("LS2", "Belt tight")
    LS3 = LimitSwitch("LS3", "Door closed")
    PX1 = Sensor("PX1", "Part in place").pin("BU", N)
with Sheet("Control"):
    with power(P, ret=N):
        with wire(PB1.nc, Or(PB2, R1), TB1.T, LS1.no, LS2.no): load(R1)
        with wire(PX1): load(R2)
        with wire(LS3.no): load(R3)
        with wire(R3): load(PL1)
        with wire(R2): load(PL2)
"""

# Three devices side by side, each in a place of its own, and the same in the row under them.
# The name of the place of PL1 is much wider than the lamp, which stands beside the right rail.
DEEP = """
from ferrule import *
from ferrule.hardware.generic import *
with Location("Panel"):
    P, N = Rail.supply("24vdc", "0vdc")
    R1 = ControlRelay("R1")
    R2 = ControlRelay("R2").spare("contact")
with Location("The panel door of the packing line"):
    PL1 = PilotLight("PL1", color="green")
with Location("The first conveyor"):
    LS1 = LimitSwitch("LS1")
    LS5 = LimitSwitch("LS5")
with Location("The second conveyor"):
    LS2 = LimitSwitch("LS2")
    LS4 = LimitSwitch("LS4")
with Location("The third conveyor"):
    LS3 = LimitSwitch("LS3")
    LS6 = LimitSwitch("LS6")
with Sheet("One"):
    with power(P, ret=N):
        with wire(LS1.no, LS2.no("20", color="VIO"), LS3.no): load(R1)
        with wire(LS4.no, LS5.no, LS6.no): load(R2)
        with wire(R1): load(PL1)
"""

# Two switches in a row between two rows with one switch each. The box around the outer two
# would cut the box of the middle row in part.
SHORT_LONG_SHORT = """
from ferrule import *
from ferrule.hardware.generic import *
with Location("Panel"):
    P, N = Rail.supply("24vdc", "0vdc")
    R1, R2, R3 = [ControlRelay(f"R{i}").spare("contact") for i in (1, 2, 3)]
with Location("Field"):
    LS1, LS2, LS3, LS4 = [LimitSwitch(f"LS{i}") for i in (1, 2, 3, 4)]
with Sheet("One"):
    with power(P, ret=N):
        with wire(LS1.no): load(R1)
        with wire(LS2.no, LS3.no): load(R2)
        with wire(LS4.no): load(R3)
"""

# The spare core of the cable puts a track between the motor and its ground row.
SPARE_CORE_ABOVE_THE_GROUND_ROW = """
from ferrule import *
from ferrule.hardware.generic import *
MAIN, FIELD = Location("Panel"), Location("Field")
with MAIN:
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    PE = Rail.earth("PE")
    Q1 = Breaker("Q1", poles=3)
with FIELD:
    X1 = Strip("X1", G=Terminals([1, 2, 3, "PE"]))
    M1 = Motor("MTR1")
W1 = Cable("W1", cores=["BN", "BK", "GY", "GNYE"], ends=(FIELD, FIELD))
with Sheet("S"):
    with power(L1, L2, L3), wire(Q1, X1[1, 2, 3], (W1.BN, W1.BK, W1.GY)): load(M1)
    with power(PE), wire(X1.PE): feed(M1.earth)
"""

# The location of each device in turn, "Main" for the panel. With the first pattern, most
# neighbors are in two places. The next one has only the field, so runs of each length stand
# over each other. The last two have long runs with a break at places that shift from row to row.
# The wide name is wider than most symbols.
WIDE = "Conveyor drive end"
SPREADS = {
    "mixed": (WIDE, "Main", WIDE, "Door", WIDE, "Main"),
    "all outside": ("Field",),
    "one inside": (WIDE, WIDE, WIDE, WIDE, "Main"),
    "two runs": ("Field", "Field", WIDE, WIDE, WIDE, "Field", "Main"),
}

# The description of each device in turn.
DESCRIPTIONS = (
    "Guard door closed",
    "Belt",
    "Infeed belt runs in the reverse direction",
    "Pump number one starter main breaker",
)

# One device in a box whose name is wider than the symbol. The description is wider still when
# it stands on one line.
WIDE_NAMES = {
    "three lines": """
from ferrule import *
from ferrule.hardware.generic import *
with Location("Panel"):
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    M1 = Motor("MTR1")
with Location("Conveyor drive end"):
    Q1 = Breaker("Q1", "Guard door closed", poles=3)
with Sheet("One"):
    with power(L1, L2, L3), wire(Q1): load(M1)
""",
    "one line": """
from ferrule import *
from ferrule.hardware.generic import *
with Location("Panel"):
    P, N = Rail.supply("24vdc", "0vdc")
    R1 = ControlRelay("R1").spare("contact")
with Location("Operator station"):
    LS1 = LimitSwitch("LS1", "Pump number one starter main breaker")
with Sheet("One"):
    with power(P, ret=N), wire(LS1.no): load(R1)
""",
    "a color": """
from ferrule import *
from ferrule.hardware.generic import *
with Location("Panel"):
    P, N = Rail.supply("24vdc", "0vdc")
    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")
    PL4 = PilotLight("PL4", color="green")
with Location("Field"):
    LS3 = LimitSwitch("LS3", "Infeed belt runs in the reverse direction for the outfeed")
with Sheet("One"):
    with power(P, ret=N):
        with wire(LS1.no("1", color="VIO"), Or(LS2.no("2", color="VIO"), LS3.no)): load(PL4)
""",
}

# Field switches with descriptions: two in one row, and one in each of the next two rows.
SWITCHES = """
from ferrule import *
from ferrule.hardware.generic import *
with Location("Panel"):
    P, N = Rail.supply("24vdc", "0vdc")
    R1 = ControlRelay("R1", "Guards closed").spare("contact")
    R2 = ControlRelay("R2", "Pump permit").spare("contact")
    R3 = ControlRelay("R3", "Conveyor permit").spare("contact")
with Location("Field"):
    LS1 = LimitSwitch("LS1", "Guard door closed")
    LS2 = LimitSwitch("LS2", "Rear door closed")
    LS3 = LimitSwitch("LS3", "Pump number one starter main breaker")
    LS4 = LimitSwitch("LS4", "Infeed belt runs")
with Sheet("One"):
    with power(P, ret=N):
        with wire(LS1.no, LS2.no): load(R1)
        with wire(LS3.no): load(R2)
        with wire(LS4.no): load(R3)
"""

RAILS = """
from ferrule import *
from ferrule.hardware.generic import *
with Location("Panel"):
    P, N = Rail.supply("24vdc", "0vdc")
"""


def boxes(page: Page) -> list[tuple[str, list[str]]]:
    """Return the location of each box of *page*, with the tags in it."""
    glyphs = page.placed.grid.glyphs
    return [
        (each.text, [glyphs[index].text for index in each.at.glyphs])
        for each in page.placed.entries
        if isinstance(each.at, AtBox)
    ]


def every_box(found: Package) -> list[tuple[str, list[str]]]:
    return [each for page in found.pages for each in boxes(page)]


def wraps(placed: Placed) -> dict[tuple[object, str], list[str]]:
    """Return the lines of each text of *placed* that may wrap, by its anchor and its words."""
    return {
        (entry.at, entry.text): [text.text for text in put.texts]
        for put in placed.puts
        for entry in [placed.entries[put.entry]]
        if entry.wrap
    }


def narrowed(call: PlaceCall) -> list[str]:
    """Return each text of a symbol that prints more lines than on the same page without the boxes.

    The comments don't count. A comment takes the room that the columns
    leave, and a box is part of a column. *call* is the call that placed the
    page. Its references are stand-ins, which can be wider than the texts that
    the page prints in the end.

    The boxes can make a page too long for the paper. Its lanes are then
    closer, or the texts under its arrows stand beside the loads
    (`ferrule.grid.place._fitting`). Each of the two leaves the texts less
    room. So the page without the boxes is placed in the same way, also when
    it would fit the paper without that.
    """
    grid, given, style, room = call
    _, placed = _fitting(grid, given, style, room, "sides")
    assert placed is not None
    beside, close = next(
        way
        for way in product((False, True), repeat=2)
        if _spaced(grid, given, style, room, "sides", *way)[1] == placed
    )
    entries = tuple(entry for entry in given if not isinstance(entry.at, AtBox))
    _, without = _spaced(grid, entries, style, room, "sides", beside, close)
    assert without is not None
    bare = wraps(without)
    return [
        f"{text!r} prints {lines} with the boxes, and {bare[at, text]} without them"
        for (at, text), lines in wraps(placed).items()
        if isinstance(at, OnGlyph) and len(lines) > len(bare[at, text])
    ]


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[PlaceCall]:
    """Return the list that gets the arguments with which `place()` returns each page of `package()`."""
    made: list[PlaceCall] = []
    placed = Fitter.placed

    def kept(self: Fitter, page: Grid) -> Placed:
        found = placed(self, page)
        made.append((page, found.entries, self.style, self.rows(page)))
        return found

    monkeypatch.setattr(Fitter, "placed", kept)
    return made


def scattered(built: BuiltProject, spread: str = "mixed") -> BuiltProject:
    """Return *built* with its devices and its strips spread over locations as `SPREADS` says.

    Each device gets the next of `DESCRIPTIONS`. A long one wraps in the room that it has.
    """
    turn, texts = cycle(SPREADS[spread]), cycle(DESCRIPTIONS)
    return replace(
        built,
        devices=tuple(
            replace(each, location=next(turn), description=next(texts)) for each in built.devices
        ),
        strips=tuple(replace(each, location=next(turn)) for each in built.strips),
        panels=("Main",),
    )


@pytest.mark.parametrize(
    ("text", "way", "spread"), cross(COMPOSED, {n: n for n in WAYS}, {n: n for n in SPREADS})
)
def test_each_device_outside_the_panel_stands_in_the_box_of_its_own_location(
    text: str, way: str, spread: str, calls: list[PlaceCall]
) -> None:
    built = scattered(build(text), spread)
    found = package(built, WAYS[way])
    assert page_checks.location_faults(built, found, WAYS[way]) == []
    for page in found.pages:
        assert overlaps(page.placed) == [], page.label
    assert len(calls) == len(found.pages)
    assert [each for call in calls for each in narrowed(call)] == []


def test_a_box_ends_past_its_name_or_its_last_symbol() -> None:
    built = build("""
from ferrule import *
from ferrule.hardware.generic import *
with Location("Panel"):
    P, N = Rail.supply("24vdc", "0vdc")
    R1 = ControlRelay("R1").spare("contact")
with Location("Conveyor drive end"):
    TB1 = Strip("TB1", T=Terminals(2))
with Sheet("One"):
    with power(P, ret=N), wire(TB1[1], TB1[2]): load(R1)
""")
    style = WAYS["us"]
    found = package(built, style)
    (page,) = found.pages
    placed = page.placed
    (put,) = [p for p in placed.puts if isinstance(placed.entries[p.entry].at, AtBox)]
    at = placed.entries[put.entry].at
    assert isinstance(at, AtBox)
    frame = symbols.ink(list(put.shapes), style)
    ink = [placed.glyphs[i].box for i in at.glyphs]
    ink += [fonts.box(t, style) for t in put.texts]
    for p in placed.puts:
        anchor = placed.entries[p.entry].at
        if isinstance(anchor, OnGlyph) and anchor.glyph in at.glyphs:
            ink += [fonts.box(t, style) for t in p.texts]
    right = max(box.x + box.w for box in ink)
    assert frame.x + frame.w - right == pytest.approx(style.line_clear)
    assert page_checks.package_faults(built, found, style) == []


def test_a_box_does_not_narrow_a_description_outside_it(calls: list[PlaceCall]) -> None:
    built = scattered(
        build("""
from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    R5 = ControlRelay("R5").spare("contact")
    R6 = ControlRelay("R6").spare("contact")
with Sheet("S"):
    with power(P):
        with wire(LS3.no) as X1: ...
    with power(X1, ret=N):
        with wire(Or(LS4.no, LS5.no)): load(R5)
        load(R6)
"""),
        "one inside",
    )
    found = package(built, WAYS["iec"])
    (page,) = found.pages
    held = {i for e in page.placed.entries if isinstance(e.at, AtBox) for i in e.at.glyphs}
    outside = [
        lines
        for (at, text), lines in wraps(page.placed).items()
        if isinstance(at, OnGlyph) and at.glyph not in held and text == "Guard door closed"
    ]
    assert held
    assert outside
    assert all(lines == ["Guard door closed"] for lines in outside)
    assert [each for call in calls for each in narrowed(call)] == []
    assert page_checks.package_faults(built, found, WAYS["iec"]) == []


def test_a_side_of_a_box_leaves_the_room_of_a_text_on_a_full_level_page(
    calls: list[PlaceCall],
) -> None:
    built = build("""
from ferrule import *
from ferrule.hardware.generic import *
with Location("Panel"):
    P, N = Rail.supply("24vdc", "0vdc")
    LS1, LS3, LS4 = [LimitSwitch(f"LS{n}", "Belt") for n in (1, 3, 4)]
    R1 = ControlRelay("R1", "Infeed belt runs in the reverse direction").spare("contact")
with Location("Conveyor drive end"):
    LS2 = LimitSwitch("LS2", "Belt")
with Sheet("One"):
    with power(P, ret=N), wire(LS1.no, LS2.no, LS3.no, LS4.no): load(R1)
""")
    style = replace(WAYS["us"], sheet_size=PAPERS["letter"])
    found = package(built, style)
    (page,) = found.pages
    (lines,) = [each for (_, text), each in wraps(page.placed).items() if text.startswith("Infeed")]
    assert lines == ["Infeed belt runs in the", "reverse direction"]
    assert [each for call in calls for each in narrowed(call)] == []
    assert page_checks.package_faults(built, found, style) == []


def test_a_text_wraps_when_a_box_moves_a_wire_number_beside_it(calls: list[PlaceCall]) -> None:
    built = build("""
from ferrule import *
from ferrule.hardware.generic import *
with Location("Panel"):
    P, N = Rail.supply("24vdc", "0vdc")
    S8, S12 = [Pushbutton(f"S{n}", contacts="NC") for n in (8, 12)]
    S13, S16 = [LimitSwitch(f"S{n}") for n in (13, 16)]
    S17 = Pushbutton("S17", "Tank level is high", contacts="NO")
    R2, R4, R6 = [ControlRelay(f"R{n}") for n in (2, 4, 6)]
with Location("Field"):
    S7 = LimitSwitch("S7")
    S11, S14, S15 = [Pushbutton(f"S{n}", contacts="NO") for n in (11, 14, 15)]
    S22 = Pushbutton("S22", contacts="NC")
    R1, R3 = [PilotLight(f"R{n}", color="green") for n in (1, 3)]
with Sheet("One"):
    with power(P, ret=N):
        with wire(Or(S7.no, S8.nc)): load(R1)
        with wire(R2, S11, S12.nc, S13.no): load(R3)
        comment("Runs the pump when the guard door is closed and the tank is not empty.")
        with wire(R2, S14, S15, S16.no, S17): load(R4)
        with wire(S22.nc): load(R6)
""")
    found = package(built, replace(WAYS["iec"], comments="start"))
    (page,) = found.pages
    assert "page-crowded" not in [each.code for each in found.findings]
    (call,) = calls
    # Without the boxes, the number stands elsewhere, and the text has room on one line.
    assert narrowed(call) == [
        "'Tank level is high' prints ['Tank level is', 'high'] with the boxes, "
        "and ['Tank level is high'] without them"
    ]
    assert overlaps(page.placed) == []


def test_a_text_wraps_when_the_boxes_bring_the_lanes_of_a_page_closer(
    calls: list[PlaceCall],
) -> None:
    """The page is too long with its boxes and short enough without them (#657).

    So only the page with the boxes has closer lanes, and LS2 has less room
    beside one of them. No box takes that room.
    """
    built = build("""
from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    LS = [LimitSwitch(f"LS{n}") for n in range(18)]
    R1 = ControlRelay("R1").spare("contact")
with Sheet("One"):
    with power(P, ret=N):
        with wire(
            Or(
                LS[1].no,
                And(LS[2].no, LS[3].no),
                And(Or(LS[4].no, LS[5].no, LS[6].no), LS[7].no),
            ),
            LS[8].no,
            LS[9].no,
            Or(LS[10].no, LS[11].no, And(LS[12].no, LS[13].no)),
            LS[16].no,
            LS[17].no,
        ): load(R1)
""")
    package(scattered(built, "all outside"))
    ((grid, given, style, room),) = calls
    assert room is not None
    _, wide = _spaced(grid, given, style, room, "sides")
    assert wide is not None
    # The room is one point shorter than this page.
    room = replace(room, w=wide.width - style.margin - style.zone_band - room.x - 1)

    def printed(entries: tuple[Entry, ...]) -> list[str]:
        (glyph,) = [i for i, each in enumerate(grid.glyphs) if each.text == "LS2"]
        placed = place(grid, entries, style, room)
        found = wraps(placed).items()
        (lines,) = [
            lines for (at, _), lines in found if isinstance(at, AtSlot) and at.glyph == glyph
        ]
        return lines

    assert printed(given) == ["Infeed belt runs in", "the reverse", "direction"]
    bare = tuple(entry for entry in given if not isinstance(entry.at, AtBox))
    assert printed(bare) == ["Infeed belt runs in", "the reverse direction"]
    assert narrowed((grid, given, style, room)) == []


@pytest.mark.parametrize("way", STYLES)
def test_a_text_with_a_kept_width_stands_on_nothing(way: str, calls: list[PlaceCall]) -> None:
    built = build("""
from ferrule import *
from ferrule.hardware.generic import *
with Location("Panel"):
    P, N = Rail.supply("24vdc", "0vdc")
    LS1, LS2, LS3, LS4 = [LimitSwitch(f"LS{n}", "Tank level is high") for n in (1, 2, 3, 4)]
    R1 = ControlRelay("R1", "Pump number one starter main breaker")
    R2 = ControlRelay("R2", "Infeed belt runs in the reverse direction")
with Location("Field"):
    PB1 = Pushbutton("PB1", "Start", contacts="NO")
with Sheet("One"):
    with power(P, ret=N):
        comment("Runs the pump when the guard door is closed and the tank is not empty.")
        with wire(LS1.no("20", color="VIO"), PB1, LS2.no("21", color="VIO")): load(R1)
        comment("The belt stops at the end of the shift.")
        with wire(R1, Or(LS3.no("22", color="VIO"), R2), LS4.no): load(R2)
""")
    package(built, STYLES[way])
    kinds = set()
    for grid, entries, style, room in calls:
        track = len(grid.tracks) - 1
        entries = (*entries, Entry("labels", AtRoom(track), "A note under the rows"))
        placer = _Placer(grid, entries, style, room)
        placer.sized()
        # Every text outside the box wants far more room than there is beside its symbol.
        outside = [
            index
            for index in placer.kept
            if isinstance(at := entries[index].at, OnGlyph) and at.glyph not in placer.box_of
        ]
        assert outside
        placer.kept |= dict.fromkeys(outside, 1000.0)
        page = placer._settled("sides")
        assert overlaps(page) == []
        kinds |= {type(entries[put.entry].at) for put in page.puts if put.texts}
    assert {AtLead, AtWire, AtList, AtComment, AtRoom, AtBox} <= kinds


@pytest.mark.parametrize(
    ("way", "lines"),
    [
        ("us", [["Guard door", "closed"], ["Pump number one starter", "main breaker"]]),
        ("iec", [["Guard door closed"], ["Pump number", "one starter", "main breaker"]]),
    ],
)
def test_a_description_in_a_box_prints_the_lines_that_it_has_without_the_box(
    way: str, lines: list[list[str]], calls: list[PlaceCall]
) -> None:
    built = build(SWITCHES)
    found = package(built, WAYS[way])
    (page,) = found.pages
    assert boxes(page)
    printed = {text: held for (_, text), held in wraps(page.placed).items()}
    assert [printed["Guard door closed"], printed["Pump number one starter main breaker"]] == lines
    assert [each for call in calls for each in narrowed(call)] == []
    assert page_checks.package_faults(built, found, WAYS[way]) == []


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("text", WIDE_NAMES.values(), ids=WIDE_NAMES)
def test_no_wire_number_stands_on_the_side_of_a_box_with_a_wide_text(text: str, way: str) -> None:
    built = build(text)
    found = package(built, WAYS[way])
    assert every_box(found)
    assert page_checks.package_faults(built, found, WAYS[way]) == []
    assert [each for page in found.pages for each in overlaps(page.placed)] == []


@pytest.mark.parametrize("way", WAYS)
def test_the_examples_and_the_shop_drawing_hold_the_rule(way: str) -> None:
    folder = Path(__file__).parent.parent / "examples"
    for built in (
        build(SHOP),
        build(DEEP),
        build(SHORT_LONG_SHORT),
        build(SPARE_CORE_ABOVE_THE_GROUND_ROW),
        *(ferrule.build(ferrule.record(folder / n / f"{n}.py")) for n in ("pump", "tumbler")),
    ):
        found = package(built, WAYS[way])
        assert every_box(found)
        assert page_checks.package_faults(built, found, WAYS[way]) == []


def test_the_check_finds_a_page_with_no_box(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ferrule.grid.layers, "areas", lambda *_: ())
    built = build(SHOP)
    faults = page_checks.location_faults(built, package(built))
    assert "page 2: PB1 in Door stands in 0 boxes" in faults


def test_the_check_finds_a_box_with_no_name_or_with_the_text_of_another_symbol() -> None:
    built = build(SHOP)
    found = package(built)
    (page,) = found.pages
    placed = page.placed

    def patched(entry: int, texts: Callable[[Put], tuple[Text, ...]]) -> list[str]:
        puts = tuple(
            replace(put, texts=texts(put)) if put.entry == entry else put for put in placed.puts
        )
        pages = replace(found, pages=(replace(page, placed=replace(placed, puts=puts)),))
        return page_checks.location_faults(built, pages)

    (box, frame), *_ = [
        (index, put)
        for put in placed.puts
        for index in [put.entry]
        if isinstance(placed.entries[index].at, AtBox)
    ]
    assert any("PB1, which is in Door" in fault for fault in patched(box, lambda put: ()))
    # The tag of R3, which is in the panel, moves onto the name of the box.
    tag = next(put.entry for put in placed.puts if [t.text for t in put.texts] == ["R3"])
    (name,) = frame.texts
    moved = patched(tag, lambda put: (replace(put.texts[0], x=name.x + 9, y=name.y),))
    assert any("'R3' stands in a box of Door" in fault for fault in moved)


@pytest.mark.parametrize(
    ("way", "step", "parted"),
    [
        # A name is wide along the lines of a level page, and across those of an upright one.
        # `_part` grows those bands too, for the sides and for the texts. So a side there lacks
        # room only when both steps leave it out. The other bands have the one step alone.
        ("us", "_fit_boxes_along", False),
        ("iec-level", "_fit_boxes_along", False),
        ("iec", "_fit_boxes_across", False),
        ("us", "_fit_boxes_across", True),
        ("iec-level", "_fit_boxes_across", True),
    ],
)
def test_the_check_finds_a_side_with_no_room(
    way: str, step: str, parted: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    def still(self: _Placer, laid: Any) -> None:
        sizes = [list(each) for each in (self.before, self.after, self.above, self.below)]
        real(self, laid)
        self.before, self.after, self.above, self.below = sizes

    real = getattr(_Placer, step)
    monkeypatch.setattr(_Placer, step, still)
    if not parted:
        monkeypatch.setattr(_Placer, "_part", lambda self, columns: None)
    # In these drawings, symbols of two locations stand one over the other.
    ids = ("a terminal group, an or, later, 1 lines", "two prox on one return core")
    stacked = [scattered(build(c.values[0])) for c in COMPOSED if c.id in ids]
    assert len(stacked) == len(ids)
    found = []
    for built in (build(SHOP), build(DEEP), *stacked):
        pages = package(built, STYLES[way])
        found += page_checks.location_faults(built, pages, STYLES[way])
    assert found


@pytest.mark.parametrize("way", STYLES)
def test_a_run_of_one_location_shares_a_box(way: str) -> None:
    found = package(build(SHOP), STYLES[way])
    drive = [tags for name, tags in every_box(found) if name == "Conveyor drive end"]
    door = [tags for name, tags in every_box(found) if name == "Door"]
    assert ["LS1", "LS2"] in drive
    assert ["PL1", "PL2"] in door
    # A contact of R1, which is in the panel, stands beside PB2.
    assert all("R1" not in tags for tags in (*drive, *door))


@pytest.mark.parametrize("way", STYLES)
def test_no_box_cuts_another_box_of_its_location_in_part(way: str) -> None:
    found = every_box(package(build(SHORT_LONG_SHORT), STYLES[way]))
    assert found == [("Field", ["LS1"]), ("Field", ["LS2", "LS3"]), ("Field", ["LS4"])]


@pytest.mark.parametrize("way", STYLES)
def test_a_motor_and_the_earth_pin_of_its_ground_row_share_a_box(way: str) -> None:
    found = every_box(package(build(SPARE_CORE_ABOVE_THE_GROUND_ROW), STYLES[way]))
    assert [tags for _, tags in found if "MTR1" in tags] == [["MTR1", "MTR1:PE"]]


@pytest.mark.parametrize("way", STYLES)
def test_a_terminal_of_the_panel_parts_two_runs(way: str) -> None:
    rows = """
    TB1 = Strip("TB1", T=Terminals(1))
    R1 = ControlRelay("R1").spare("contact")
with Location("Field"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
with Sheet("One"):
    with power(P, ret=N):
        with wire(LS1.no, TB1.T, LS2.no): load(R1)
"""
    found = package(build(RAILS + rows), STYLES[way])
    assert every_box(found) == [("Field", ["LS1"]), ("Field", ["LS2"])]


@pytest.mark.parametrize("way", STYLES)
def test_a_box_that_a_page_cut_parts_is_closed_on_each_page(way: str) -> None:
    n = range(1, 61)
    text = RAILS + "".join(f'    R{i} = ControlRelay("R{i}").spare("contact")\n' for i in n)
    text += 'with Location("Field"):\n'
    text += "".join(f'    LS{i} = LimitSwitch("LS{i}")\n' for i in n)
    text += 'with Sheet("One"):\n    with power(P, ret=N):\n'
    text += "".join(f"        with wire(LS{i}.no): load(R{i})\n" for i in n)
    built = build(text)
    found = package(built, STYLES[way])
    assert len(found.pages) > 1
    assert [len(boxes(page)) for page in found.pages] == [1] * len(found.pages)
    assert page_checks.location_faults(built, found, STYLES[way]) == []


def test_the_panel_is_the_location_of_the_supply() -> None:
    assert build(SHOP).panels == ("Panel",)


def test_no_box_stands_where_the_drawing_does_not_say_which_location_is_the_panel() -> None:
    text = SHOP.replace(
        'with Location("Panel"):\n    P, N = Rail.supply("24vdc", "0vdc")\n',
        'P, N = Rail.supply("24vdc", "0vdc")\nwith Location("Panel"):\n',
    )
    built = build(text)
    assert built.panels == ()
    assert every_box(package(built, PRESETS["us"])) == []


def test_a_location_with_a_supply_and_no_device_is_not_the_panel() -> None:
    """The power comes from a location that has only the supply. So nothing says which one is the panel."""
    text = SHOP.replace(
        'with Location("Panel"):\n    P, N = Rail.supply("24vdc", "0vdc")\n',
        'with Location("MCC1"):\n    P, N = Rail.supply("24vdc", "0vdc")\nwith Location("Panel"):\n',
    )
    built = build(text)
    assert built.panels == ()
    assert every_box(package(built, PRESETS["us"])) == []


def test_no_box_stands_around_either_of_two_panels() -> None:
    """Each of the two locations has a supply and devices, so the build calls neither the other panel."""
    text = """
from ferrule import *
from ferrule.hardware.generic import *
with Location("One"):
    P, N = Rail.supply("24vdc", "0vdc")
    R1 = ControlRelay("R1")
with Location("Two"):
    P2, N2 = Rail.supply("48vdc", "0v2")
    R2 = ControlRelay("R2")
with Location("Field"):
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
with Sheet("A"):
    with power(P, ret=N):
        with wire(LS1.no, R2): load(R1)
    with power(P2, ret=N2):
        with wire(LS2.no, R1): load(R2)
"""
    built = build(text)
    assert built.panels == ("One", "Two")
    assert {name for name, _ in every_box(package(built, PRESETS["us"]))} == {"Field"}


@pytest.mark.parametrize("way", STYLES)
def test_the_side_of_a_box_is_one_dash_dot_line_around_its_devices(way: str) -> None:
    built, style = build(SHOP), STYLES[way]
    page = package(built, style).pages[0]
    count = len(areas(page.placed.grid, built))
    drawn = [
        shape
        for put in page.placed.puts
        for shape in put.shapes
        if isinstance(shape, Polyline) and shape.role == "location"
    ]
    assert len(drawn) == count > 1
    assert all(len(set(shape.points)) == 4 for shape in drawn)
    assert all(shape.points[0] == shape.points[-1] for shape in drawn)
    assert len(style.pens.location.between) == 3
    assert svg(draw(built, page), style).count('class="location"') >= count


@pytest.mark.parametrize("side", [100, 31.5, 9])
def test_a_dash_dot_line_starts_and_ends_on_a_dash_and_dashes_around_each_corner(
    side: float,
) -> None:
    points = ((0, 0), (60, 0), (60, side), (0, side), (0, 0))
    pen = Pen(0.5, 8, (2, 1, 2))
    rule = dashes(points, pen)
    # A dash, and then a gap, a dot, a gap and a dash each time.
    assert len(rule) % 4 == 1
    assert all(rule[i : i + 3] == [2, 1, 2] for i in range(1, len(rule), 4))
    ends = [0.0, *accumulate(rule)]
    assert ends[-1] >= 120 + 2 * side
    for corner in (60, 60 + side, 120 + side):
        (at,) = [i for i in range(len(rule)) if ends[i] < corner < ends[i + 1]]
        assert at % 4 == 0


def test_a_scene_that_asks_for_no_fit_repeats_the_pen_of_the_dash_dot_line() -> None:
    scene = Scene(20, 20, (Polyline(((0, 0), (9, 0)), "location"),))
    style = replace(STYLE, pens=replace(STYLE.pens, location=Pen(0.5, 8, (2, 1, 2))))
    assert ".location{stroke-width:0.5;stroke-dasharray:8 2 1 2}" in svg(scene, style)
