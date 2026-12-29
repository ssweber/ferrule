"""Each text of a page keeps the clear gap around it, however the texts of the page change.

A test here turns one kind of text the other way, makes it longer or
larger, or widens the gap. It then measures the paper around every text
with `text_room.near_texts()`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any, cast

import page_checks
import pytest
import test_label_room as room
import test_shapes as shapes
from crossed import covering, cross
from test_grid import PUMP, TUMBLER
from text_room import near_texts
from ways import WAYS, directed, reading

import ferrule
from ferrule import fonts
from ferrule.built import BuiltProject
from ferrule.drawing import FONTS
from ferrule.flow import UPRIGHT
from ferrule.grid import refs, sheet
from ferrule.grid.cells import CAPSULES, Grid
from ferrule.grid.layers import AtBox, AtComment, AtLead, AtSlot, AtWire, Entry, layers
from ferrule.grid.overlaps import overlaps
from ferrule.grid.page import Package, package
from ferrule.scene import Font
from ferrule.style import PRESETS, Look, Style, TextLevel, looked

Change = Callable[[Style, pytest.MonkeyPatch], Style]
"""Changes the texts of a page. It returns the style to draw in, and may patch the words of the page."""


def kind_of(entry: Entry) -> Font | None:
    """Return the kind of the text of *entry*, or None when the test leaves its words alone."""
    match entry.at:
        case AtSlot(name=name):
            return FONTS[name]
        case AtLead():
            return "number"
        case AtWire():
            return "pin"
        case AtComment():
            return "note"
        case AtBox():
            return "description"
        case _:
            return None


def longer(kind: Font) -> Change:
    """Return the change that adds letters to each text of kind *kind*, some of them under the baseline.

    The markings of the cores of a cable keep their words, because the
    symbol of the cable measures them before the page has any text.
    """

    def words(grid: Grid, built: BuiltProject, style: Style) -> tuple[Entry, ...]:
        out: list[Entry] = []
        for entry in layers(grid, built, style):
            core = (
                isinstance(entry.at, AtSlot)
                and entry.at.name == "pin"
                and grid.glyphs[entry.at.glyph].symbol in CAPSULES
            )
            if entry.text and not core and kind_of(entry) == kind:
                more = " longer words" if entry.wrap else "-LONGER,gy"
                entry = replace(entry, text=entry.text + more)
            out.append(entry)
        return tuple(out)

    def change(style: Style, monkeypatch: pytest.MonkeyPatch) -> Style:
        monkeypatch.setattr(refs, "layers", words)
        monkeypatch.setattr(sheet, "layers", words)
        return style

    return change


def printed(style: Style, **changes: Any) -> Style:
    """Return *style* with *changes* to its table of texts, and every size worked out again."""
    return looked(replace(style, text=replace(style.text, **changes)), style.look or Look())


def larger(kind: Font) -> Change:
    """Return the change that prints each text of kind *kind* half as large again."""

    def change(style: Style, _: pytest.MonkeyPatch) -> Style:
        level = replace(style.text[kind], size=style.types[kind].size * 1.5)
        return printed(style, **{kind: level})

    return change


def turned(kind: Font) -> Change:
    """Return the change that turns each text of kind *kind* the other way."""
    return lambda style, _: reading(style, **{kind: not style.types[kind].along})


def with_turned_pins(change: Change) -> Change:
    """Return the change that turns the pin names and then makes *change*."""
    return lambda style, monkeypatch: change(reading(style, pin=True), monkeypatch)


def wider(style: Style, _: pytest.MonkeyPatch) -> Style:
    """Return *style* with a clear gap three times as wide."""
    return printed(style, gap=style.text.gap * 3)


KINDS: tuple[Font, ...] = (
    "tag",
    "port",
    "cable",
    "description",
    "pin",
    "number",
    "rail",
    "note",
    "xref",
)
CHANGES: dict[str, Change] = {
    **{f"longer {kind}": longer(kind) for kind in KINDS},
    **{f"larger {kind}": larger(kind) for kind in KINDS},
    **{f"turned {kind}": turned(kind) for kind in KINDS},
    "wider gap": wider,
    "turned and longer pin": with_turned_pins(longer("pin")),
    "turned and larger pin": with_turned_pins(larger("pin")),
    "turned pin and wider gap": with_turned_pins(wider),
}
GENERATED = {shapes._name(*each): each for each in shapes._combinations()}
"""Where each generated drawing starts, how its row ends, and how many lines it has, by its name."""

SAMPLE = {
    shapes._name(*each)
    for each in covering(
        [each for name, each in GENERATED.items() if name in shapes.GENERATED_USUAL], long={0, 1}
    )
}
"""Generated drawings with each kind of start and each kind of end at least once."""

COMPOSED: list[Any] = [
    *(case for case in room.COMPOSED if case.id in SAMPLE),
    *[case for case in room.COMPOSED if case.id not in GENERATED][::25],
]
DRAWINGS: list[Any] = [
    pytest.param(TUMBLER, id="tumbler"),
    pytest.param(PUMP, id="pump"),
    *COMPOSED,
]


def test_the_sample_has_each_kind_of_start_and_of_end() -> None:
    taken = [GENERATED[case.id] for case in COMPOSED if case.id in GENERATED]
    assert {start for start, _, _, _ in taken} == set(shapes.SOURCES)
    assert {end for _, end, _, _ in taken} == set(shapes.ITEMS)
    assert {lines for _, _, _, lines in taken} == {1, 3}


SPREAD_MOTOR = "group of a core, a terminal and a bank"
"""A motor beside parts that spread its three lines."""

CASES = cross(DRAWINGS, CHANGES, WAYS)


def built_of(drawing: object) -> BuiltProject:
    """Return the build of *drawing*, which is the text of a panel or the path of one."""
    if isinstance(drawing, str):
        return room.build(drawing)
    return ferrule.build(ferrule.record(cast(Any, drawing)))


def lost(pages: Package) -> list[str]:
    """Return each finding of *pages* about a wire that no page draws, or draws wrong."""
    codes = ("page-mismatch", "wire-not-drawn")
    return sorted(f"{f.code}: {f.problem}" for f in pages.findings if f.code in codes)


def near(built: BuiltProject, pages: Package) -> list[str]:
    """Return each text of *pages* that has less than the clear gap on one of its sides."""
    return [
        f"{each} on page {page.label}"
        for page in pages.pages
        for each in near_texts(built, page, page.placed.style.clear_gap)
    ]


@pytest.mark.parametrize(("drawing", "change", "way"), CASES)
def test_no_text_touches_anything_when_a_kind_of_text_changes(
    drawing: object, change: Change, way: Style, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = built_of(drawing)
    plain = lost(package(built, way))
    pages = package(built, change(way, monkeypatch))
    assert near(built, pages) == []
    assert [each for page in pages.pages for each in overlaps(page.placed)] == []
    assert page_checks.room_faults(built, pages) == []
    assert len(lost(pages)) == len(plain)


SIDES = ("left", "right")
"""Each value of `LabelStyle.upright_pins`."""


def sided(way: str, side: str, along: bool = False) -> Style:
    """Return the style *way* with the pin names of upright pages on *side*, turned when *along* is True."""
    style = reading(WAYS[way], pin=along)
    return replace(style, labels=replace(style.labels, upright_pins=side))


SAMPLED = {case.id for case in COMPOSED}
WITH_ZIPLINKS = [case for case in room.COMPOSED if case.id in SAMPLED or case.id in room.WIRED]
"""The drawings of `COMPOSED`, and those that wire the module of a ZIPLink in every other way."""


@pytest.mark.parametrize(
    ("drawing", "side", "along"),
    cross(WITH_ZIPLINKS, {side: side for side in SIDES}, {"turned": True, "level": False}),
)
def test_each_text_of_an_upright_page_of_the_us_preset_has_room(
    drawing: str, side: str, along: bool
) -> None:
    built = built_of(drawing)
    pages = package(built, sided("us-upright", side, along))
    assert near(built, pages) == []
    assert room.faults(built, pages) == []


# Each terminal is a symbol of its own. So its name is a text of another symbol than the one whose
# wire number stands beside it.
TERMINALS = """
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply({rails})
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    TB = Strip("TB10", T=Terminals(12, wires=4))
    TC = Strip("TC100", T=Terminals(12, wires=4))
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3), wire({parts}): load(MTR1)
"""
SHORT, LONG = '"L1", "L2", "L3"', '"480V-L1", "480V-L2", "480V-L3"'
ROWS = {
    "a group": (SHORT, "TB[7, 8, 9]"),
    "two strips in one column": (SHORT, "(TB[1], TC[1], TB[2])"),
    "two groups in series": (SHORT, "TB[1, 2, 3], TB[4, 5, 6]"),
    "long wire numbers": (LONG, "TB[1, 2, 3], CB1"),
}


@pytest.mark.parametrize("terminals", ["joined", "split"])
@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("along", [True, False], ids=["turned", "level"])
@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("row", ROWS)
def test_a_wire_number_stands_clear_of_the_terminal_name_of_the_next_line(
    row: str, way: str, side: str, terminals: str, along: bool
) -> None:
    """The run gets longer for a turned name, and the lines of an upright page stay close together.

    A level name spreads the lines instead. A split terminal prints its strip
    name level, so the names of two strips side by side spread them too.
    """
    rails, parts = ROWS[row]
    text = TERMINALS.format(rails=rails, parts=parts)
    built = room.build(text)
    style = sided(way, side, along)
    style = replace(style, labels=replace(style.labels, terminals=terminals))
    pages = package(built, style)
    assert near(built, pages) == []
    assert [each for page in pages.pages for each in overlaps(page.placed)] == []
    if along and style.circuits == UPRIGHT and (terminals == "joined" or "TC" not in parts):
        (page,) = pages.pages
        assert room.spacing(page.placed, "MTR1") == [style.line_gap] * 2


@pytest.mark.parametrize("terminals", ["joined", "split"])
@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("along", [True, False], ids=["turned", "level"])
@pytest.mark.parametrize("way", WAYS)
def test_the_strip_name_of_a_ziplink_stands_level_and_clear_of_its_terminal(
    way: str, side: str, terminals: str, along: bool
) -> None:
    """The free pins of the module print its name once, on a line of its own."""
    (text,) = (
        case.values[0] for case in room.COMPOSED if case.id == "a pinned common under an output"
    )
    built = room.build(text)
    style = sided(way, side, along)
    style = replace(style, labels=replace(style.labels, terminals=terminals))
    pages = package(built, style)
    names = [
        text
        for page in pages.pages
        for put in page.placed.puts
        if page.placed.entries[put.entry].apart
        for text in put.texts
    ]
    assert names and {(text.text, text.angle) for text in names} == {("ZL1", 0)}
    assert near(built, pages) == []
    assert room.faults(built, pages) == []


# Both once printed a text on another one, and no finding said so (issue #200).
ON_THE_MOTOR = """
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
EARTH2 = Rail.earth("EARTH2")
with Location("Main"):
    CB1, CB2, CB3, CB4, CB5 = [Breaker(f"CB{n}", poles=3) for n in range(1, 6)]
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(T1):
        with wire(Or(Or(T1, T1, T1), And(CB2, CB3))):
            with wire(CB4) as Z1:
                with wire(CB5):
                    with power(Z1): load(MTR1)
                    load(MTR2)
"""
ON_A_REFERENCE = """
from ferrule import *
from ferrule.hardware.generic import *
P, N1 = Rail.supply("P", "N1")
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    LS1, LS2, LS3, LS4, LS5 = [LimitSwitch(f"LS{n}") for n in range(1, 6)]
    R1 = ControlRelay("R1")
    R2 = ControlRelay("R2")
    R3, R4, R5, R6, R7 = [ControlRelay(f"R{n}").spare("contact") for n in range(3, 8)]
    MTR1 = Motor("MTR1").pin(Earth, PE)
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    TB = Strip("TB", T=Terminals(1, wires=4))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(LS1.no) as X1: load(R1)
    with power(P, ret=N1):
        with wire(LS2.no) as X2: load(R3)
    with power(P, ret=N1):
        with wire(LS5.no) as X3: load(R6)
    with power(P, ret=N1):
        with wire(X1, TB[1]):
            load(R2)
            with power(L1, L2, L3): load(MTR1)
        with wire(CB1, X2):
            with wire(R1.contact) as Z1:
                load(R4)
            with wire(Or(And(LS3.no, CB2), X1, X1), LS4.no, Or(X3, R2.contact)) as Z2: ...
    with power(Z1, ret=N1): load(R5)
    with power(Z2, ret=N1): load(R7)
"""
# One line of MTR1 runs in the same track as a line of FEEDER_TWO, and the other two in tracks of
# FEEDER_ONE. So the lines of both names are a fixed space apart (issue #527).
NAMES_BESIDE_A_MOTOR = """
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1, CB2, CB3, CB4 = [Breaker(f"CB{n}", poles=3) for n in range(1, 5)]
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as FEEDER_ONE: ...
        with wire(CB2) as FEEDER_TWO: ...
        with wire(Or(CB3, FEEDER_ONE, FEEDER_TWO)):
            with wire(CB4):
                with power(L1, L2, L3): load(MTR1)
                load(MTR2)
"""


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize(
    "text",
    [ON_THE_MOTOR, ON_A_REFERENCE, NAMES_BESIDE_A_MOTOR],
    ids=["motor", "reference", "names"],
)
def test_two_texts_that_once_met_stand_apart(text: str, way: str) -> None:
    built = room.build(text)
    pages = package(built, WAYS[way])
    assert near(built, pages) == []
    assert room.faults(built, pages) == []


ONE_NAME_BESIDE_A_MOTOR = """
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
with Location("Main"):
    CB1, CB3, CB4 = [Breaker(f"CB{{n}}", poles=3) for n in (1, 3, 4)]
    MTR1 = Motor("MTR1").pin(Earth, PE)
    MTR2 = Motor("MTR2").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as {name}: ...
        with wire(Or(CB3, {name})):
            with wire(CB4):
                with power(L1, L2, L3): load(MTR1)
                load(MTR2)
"""


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", ["PUMP_FEEDER", "PUMP_FEEDER_ONE", "MAIN_PUMP_FEEDER_ONE"])
def test_a_long_name_with_nothing_beside_it_spreads_no_lines(name: str, way: str) -> None:
    """The name reaches past its three lines over blank paper, so the lines stay as they are."""
    built = room.build(ONE_NAME_BESIDE_A_MOTOR.format(name=name))
    style = WAYS[way]
    pages = package(built, style)
    assert near(built, pages) == []
    for page in pages.pages:
        for motor in ("MTR1", "MTR2"):
            assert room.spacing(page.placed, motor) == [style.line_gap] * 2


ONE_MOTOR = """
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply({rails})
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, PE)
with Sheet("S"):
    with power(L1, L2, L3), wire(CB1): load(MTR1)
"""


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("rails", ['"L1", "L2", "L3"', '"gy1", "gy2", "gy3"'])
def test_a_large_wire_number_stands_clear_of_the_pin_name_of_the_next_line(
    rails: str, way: str
) -> None:
    """The number has a letter under its baseline, or it has paper there (issue #528)."""
    built = room.build(ONE_MOTOR.format(rails=rails))
    pages = package(built, printed(WAYS[way], number=TextLevel("large", along=True)))
    assert near(built, pages) == []
    assert page_checks.room_faults(built, pages) == []


@pytest.mark.parametrize("way", WAYS)
def test_the_name_of_an_earth_pin_stands_clear_of_the_last_pin_of_a_motor(way: str) -> None:
    (text,) = (case.values[0] for case in room.COMPOSED if case.id == SPREAD_MOTOR)
    named = 'class Named(Motor):\n    labels = {"PE": "EARTH"}\nPANEL, FIELD ='
    text = text.replace("PANEL, FIELD =", named).replace('Motor("MTR1")', 'Named("MTR1")')
    built = room.build(text)
    assert built.errors == []
    assert near(built, package(built, WAYS[way])) == []


ONE_LAMP = """
from ferrule import *
from ferrule.hardware.generic import *
P, N = Rail.supply("P", "N")
with Location("Main"):
    PL1 = PilotLight("{tag}")
with Sheet("S"):
    with power(P, ret=N): load(PL1)
"""


@pytest.mark.parametrize("way", WAYS)
def test_a_part_whose_own_text_is_longer_than_the_page_gets_a_finding(way: str) -> None:
    pages = package(room.build(ONE_LAMP.format(tag="L" * 400)), WAYS[way])
    assert {f.code for f in pages.findings} <= {"row-too-wide", "block-too-tall"}
    assert pages.findings


def test_a_text_that_loses_the_clear_gap_gets_a_finding(monkeypatch: pytest.MonkeyPatch) -> None:
    """A name moves to half a point from its line. It touches nothing, and the page still says so."""
    built = room.build(ONE_LAMP.format(tag="PL1"))
    style = WAYS["us"]
    (page,) = package(built, style).pages
    placed = page.placed
    index, put = next(
        (i, p) for i, p in enumerate(placed.puts) if p.texts[:1] and p.texts[0].text == "PL1"
    )
    low = replace(put.texts[0], y=put.texts[0].y + style.label_gap - 0.5)
    moved = replace(
        placed, puts=(*placed.puts[:index], replace(put, texts=(low,)), *placed.puts[index + 1 :])
    )
    assert [each.touches for each in overlaps(moved)] == [False]
    assert overlaps(placed) == []


def test_a_kind_of_text_that_turns_reads_up_on_an_upright_page() -> None:
    """The pin names of a page turn with one word of the table."""
    built = built_of(PUMP)
    for along, angles in ((False, {0}), (True, {-90})):
        style = reading(directed(PRESETS["iec"], UPRIGHT), pin=along)
        texts = [
            text
            for page in package(built, style).pages
            for put in page.placed.puts
            if isinstance(at := page.placed.entries[put.entry].at, AtSlot)
            if at.name == "pin" and at.pin in ("in", "out")
            for text in put.texts
        ]
        assert texts
        assert {text.angle for text in texts} == angles


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize(
    ("key", "points"),
    [("pin_gap", 2.4), ("text_gap", 0.9), ("label_gap", 0.9), ("line_clear", 0.9)],
)
def test_no_text_is_too_close_because_a_file_sets_a_gap(key: str, points: float, way: str) -> None:
    """A gap that the user makes smaller or wider is the user's choice, and not a fault of the page.

    A text that stands on something still gets its warning.
    """
    pages = package(built_of(PUMP), replace(WAYS[way], **{key: points}))
    assert [f.message for f in pages.findings if "too close" in f.message] == []


@pytest.mark.parametrize("text", ["TBg", "TBÇ", "Ąb", "µA", "TB_A"])
def test_a_letter_under_the_baseline_counts_with_its_mark(text: str) -> None:
    assert fonts.hangs(text)
    assert not fonts.hangs("TB1 É Ü")


def test_a_greek_letter_with_a_tail_counts_as_under_the_baseline() -> None:
    """The box of each letter is the one in Adobe's metrics of the font Symbol."""
    assert [each for each in "βγζημξρςφϕχψ" if not fonts.hangs(f"3{each}")] == []
    assert [each for each in "αδεθικλνοπστυωΔΣΦΩ" if fonts.hangs(f"3{each}")] == []
