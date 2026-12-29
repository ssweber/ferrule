"""A PLC card is one box: each row of it has its terminal, its address and its comment on the page.

`rows()` reads the texts of a page, and takes the terminals and the address
of each channel from the build. The other tests check the box itself: its
rings, its columns of texts and its length.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from itertools import pairwise, permutations, product
from pathlib import Path

import page_checks
import pytest
from test_build import TUMBLER
from test_cable_drawing import PANEL, WIRED, build_text
from test_grid import ladders
from test_shapes import _record, check_grid
from ways import WAYS, reading

import ferrule
from ferrule import fonts, symbols
from ferrule.built import BuiltProject
from ferrule.drawing import Slot
from ferrule.flow import LEVEL
from ferrule.grid.cells import Glyph, parts_of
from ferrule.grid.layers import AtSlot
from ferrule.grid.overlaps import overlaps
from ferrule.grid.page import Package, Page, package
from ferrule.grid.sheet import composed
from ferrule.grid.symbol import roomy
from ferrule.iolist import channels
from ferrule.labels import labels_of
from ferrule.scene import Circle, Font, Line, Polyline
from ferrule.style import PRESETS, Look, Style, looked
from ferrule.symbols import Symbol

CLICK = """\
from ferrule import *
from ferrule.hardware.automationdirect import C0_10DD2E_D, C0_16ND3
from ferrule.hardware.generic import *

Project("Card")
P, N = Rail.supply("P", "N", volts="24vdc")
PE = Rail.earth("PE")
with Location("Panel"):
    LS1 = LimitSwitch("LS1", "Door")
    LS2 = LimitSwitch("LS2", "Lint drawer")
    LS3 = LimitSwitch("LS3", "Gate")
    CR1 = ControlRelay("CR1").spare("contact")
    CR2 = ControlRelay("CR2").spare("contact")
    PLC1 = C0_10DD2E_D("PLC1").pin(
        {("C1", "C2", "C0", "0V"): N, ("V1", "V2", "24vdc"): P, Earth: PE}
    )
    PLC2 = C0_16ND3("PLC2")
with Sheet("Inputs"):
    with power(P):
        comment("Door closed")
        with wire(LS1.no): sense(PLC1.x[1])
        comment("Drawer closed")
        with wire(LS2.no): sense(PLC1.x[2])
with Sheet("One input"):
    with power(P):
        with wire(LS3.no): sense(PLC1.x[8])
with Sheet("Outputs"):
    with power(P, ret=N):
        with wire(PLC1.y[1]): load(CR1)
        with wire(PLC1.y[2]): load(CR2)
with Sheet("No address"):
    with power(P):
        with wire(LS1.no): sense(PLC2.x[1])
        with wire(LS2.no): sense(PLC2.x[2])
"""

STYLES = pytest.mark.parametrize("preset", ["us", "iec"])


@dataclass(frozen=True)
class Row:
    """A channel of a card on a page: its first line, and its texts in the box by pin and line.

    An address has the pin None. A thermocouple input has two lines.
    """

    page: Page
    index: int
    line: int
    part: str
    texts: dict[tuple[symbols.PinName | None, int], fonts.Text]

    @property
    def words(self) -> dict[symbols.PinName | None, str]:
        """The texts on the first line, by pin."""
        return {pin: text.text for (pin, line), text in self.texts.items() if line == self.line}

    @property
    def glyph(self) -> Glyph:
        return self.page.placed.grid.glyphs[self.index]

    @property
    def symbol(self) -> Symbol:
        return self.page.placed.glyphs[self.index]


def rows(built: BuiltProject, pages: Package) -> Iterator[Row]:
    """Yield each line of each card of *pages* that draws a channel of a module."""
    known = {(c.device.tag, c.part.name) for c in channels(built)}
    for page in pages.pages:
        put = page.placed
        texts: dict[int, dict[tuple[symbols.PinName | None, int], fonts.Text]] = {}
        for each in put.puts:
            at = put.entries[each.entry].at
            if isinstance(at, AtSlot) and at.name in ("pin", "address"):
                (text,) = each.texts
                texts.setdefault(at.glyph, {})[at.pin, at.line] = text
        for index, glyph in enumerate(put.grid.glyphs):
            for line, part in parts_of(glyph):
                if part is not None and (glyph.device, part) in known:
                    lines = (line,) if glyph.parts else range(glyph.lines)
                    held = {at: text for at, text in texts[index].items() if at[1] in lines}
                    yield Row(page, index, line, part, held)


def built_card(tmp_path: Path) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(CLICK, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def sized(words: str, role: Font, style: Style, angle: float = 0) -> tuple[float, float]:
    """Return the width and the height of the box of *words*, turned by *angle*."""
    box = fonts.text_box(0, 0, words, role, "start", style, angle)
    return box.w, box.h


def sheet_rows(built: BuiltProject, style: Style, sheet: str) -> list[Row]:
    return [row for row in rows(built, package(built, style)) if row.page.title == sheet]


# ── The texts of each channel ──────────────────────────────────────────


@STYLES
@pytest.mark.parametrize("drawing", ["tumbler", "small"])
def test_each_channel_with_a_row_has_its_terminals_and_its_address_in_the_box(
    tmp_path: Path, drawing: str, preset: str
) -> None:
    built = ferrule.build(ferrule.record(TUMBLER)) if drawing == "tumbler" else built_card(tmp_path)
    parts = {(c.device.tag, c.part.name): c for c in channels(built)}
    pages = package(built, PRESETS[preset])
    seen: dict[str, str | None] = {}
    for row in rows(built, pages):
        channel = parts[row.glyph.device or "", row.part]
        assert row.words.get(None) == channel.part.address
        said = {text.text for (pin, _), text in row.texts.items() if pin is not None}
        # The terminal of the channel, and that of its common on the first row that it feeds.
        assert set(channel.pins) <= said <= set(channel.part.pins)
        seen[channel.text] = channel.part.address
    # The rows of Tumbler use X1 to X6 and Y1 to Y4. The box also has the other channels, because
    # PLC1 is on a terminal module, and a leftover pin of its cable has a line.
    tumbler = {f"PLC1.x[{n}]": f"X00{n}" for n in range(1, 9)}
    tumbler |= {f"PLC1.y[{n}]": f"Y00{n}" for n in range(1, 7)}
    small: dict[str, str | None] = {"PLC1.x[1]": "X001", "PLC1.x[2]": "X002", "PLC1.x[8]": "X008"}
    small |= {"PLC1.y[1]": "Y001", "PLC1.y[2]": "Y002", "PLC2.x[1]": None, "PLC2.x[2]": None}
    held = {name: address for name, address in seen.items() if name.startswith("PLC")}
    assert held == (tumbler if drawing == "tumbler" else small)
    assert [f for page in pages.pages for f in overlaps(page.placed)] == []
    # Each address stands on the line of its own pin, and each text stands inside the box.
    assert page_checks.package_faults(built, pages, PRESETS[preset]) == []


@STYLES
def test_a_point_that_no_row_of_the_page_uses_is_not_in_the_box(
    tmp_path: Path, preset: str
) -> None:
    found = sheet_rows(built_card(tmp_path), PRESETS[preset], "Inputs")
    assert [row.part for row in found] == ["x[1]", "x[2]"]
    assert len({row.index for row in found}) == 1


@STYLES
def test_a_card_with_one_row_prints_its_tag_and_its_terminal_apart(
    tmp_path: Path, preset: str
) -> None:
    (row,) = sheet_rows(built_card(tmp_path), PRESETS[preset], "One input")
    put = row.page.placed
    assert row.words == {"in": "X8", None: "X008"}
    said = [e.text for e in put.entries if isinstance(e.at, AtSlot) and e.at.glyph == row.index]
    assert "PLC1" in said and "PLC1:X8" not in said


@STYLES
def test_only_a_level_card_has_the_mark_of_its_figure(tmp_path: Path, preset: str) -> None:
    row = sheet_rows(built_card(tmp_path), PRESETS[preset], "Inputs")[0]
    put = row.page.placed
    held = {
        e.at.name: e for e in put.entries if isinstance(e.at, AtSlot) and e.at.glyph == row.index
    }
    assert held["refs"].mark == ("figure" if put.flow == LEVEL else None)


# ── The box ────────────────────────────────────────────────────────────


@STYLES
def test_a_card_has_a_ring_at_each_terminal_and_no_line_through_it(preset: str) -> None:
    style = PRESETS[preset]
    held: symbols.Terminals = (("in", 0), ("out", 0), ("out", 1))
    ys = (0.0, 4 * style.line_gap)
    card = symbols.spread("plc_output", ys, style, style.labels, terminals=held)
    r = style.sizes.terminal_radius
    rings = [s for s in card.shapes if isinstance(s, Circle)]
    pins = {(p.name, p.line): p for p in card.pins}
    assert len(rings) == len(held)
    for key in held:
        pin = pins[key]
        # The line of the row ends where the ring starts, and the edge of the box runs through
        # the middle of the ring.
        middle = (pin.x - pin.step[0] * r, pin.y - pin.step[1] * r)
        assert any((s.cx, s.cy, s.r) == pytest.approx((*middle, r)) for s in rings), key
    strokes: list[tuple[float, float, float, float]] = []
    for shape in card.shapes:
        if isinstance(shape, Polyline):
            strokes += [(*a, *b) for a, b in zip(shape.points, shape.points[1:], strict=False)]
    assert strokes and not any(isinstance(s, Line) for s in card.shapes)
    for ring in rings:
        for x1, y1, x2, y2 in strokes:
            near = (
                min(max(ring.cx, min(x1, x2)), max(x1, x2)),
                min(max(ring.cy, min(y1, y2)), max(y1, y2)),
            )
            assert max(abs(near[0] - ring.cx), abs(near[1] - ring.cy)) >= r - 1e-6


@STYLES
def test_the_addresses_of_a_card_are_in_line_and_past_every_name(
    tmp_path: Path, preset: str
) -> None:
    built = built_card(tmp_path)
    for sheet in ("Inputs", "Outputs"):
        found = sheet_rows(built, PRESETS[preset], sheet)
        flow = found[0].page.placed.flow
        places = [
            {
                pin: flow.spans(fonts.box(t, PRESETS[preset]))[:2]
                for (pin, _), t in row.texts.items()
            }
            for row in found
        ]
        middles = {round(sum(place[None]) / 2, 3) for place in places}
        assert len(middles) == 1, sheet
        for place in places:
            order = [place[pin] for pin in ("in", None, "out") if pin in place]
            assert all(a[1] < b[0] for a, b in zip(order, order[1:], strict=False)), sheet


ENDS: dict[str, symbols.Terminals] = {
    "in": (("in", 0),),
    "out": (("out", 0),),
    "both": (("in", 0), ("out", 0)),
}
"""The ends of a line of a card that have a terminal."""


@pytest.mark.parametrize("ends", ENDS)
@pytest.mark.parametrize("gap", [1, 2, 3, 4])
@pytest.mark.parametrize("along", [True, False], ids=["turned", "level"])
@pytest.mark.parametrize("way", WAYS)
def test_the_texts_of_a_card_keep_the_clear_gap_in_a_box_of_the_least_length(
    way: str, along: bool, gap: int, ends: str
) -> None:
    """The box is as long as `card_length` says. A page rounds that length up, which can hide a fault.

    A bracket and a comma reach under the baseline, so they show a text that
    is measured without its descender.
    """
    plain = reading(WAYS[way], pin=along)
    text = replace(plain.text, gap=gap * plain.text.gap)
    style = looked(replace(plain, text=text), plain.look or Look())
    labels, flow, held = labels_of(style), style.circuits, ENDS[ends]
    turns = labels.angle("pin", style)

    def spans(x: float, y: float, words: str, slot: Slot) -> tuple[float, float]:
        assert slot.angle == (turns if slot.name == "pin" else 0)
        printed = fonts.Text(x, y, words, slot.font, slot.anchor, slot.angle)
        return flow.spans(fonts.ink(printed, style))[:2]

    for name, address in product(("V1", "Vg,"), ("Y001", "I[0]")):
        long = flow.along(*sized(name, "pin", style, turns))
        first, last = (long if (pin, 0) in held else 0.0 for pin in ("in", "out"))
        length = labels.card_length(
            first, last, flow.along(*sized(address, "description", style)), style
        )
        card = symbols.spread(
            "plc_output",
            (0.0,),
            roomy(style, style.line_gap, style.earth_stub, style.sizes.box_half_height, length),
            style.labels,
            terminals=held,
        )
        found = sorted(
            spans(slot.x, slot.y, address if slot.name == "address" else name, slot)
            for slot in card.slots
            if slot.name == "address" or (slot.name == "pin" and (slot.pin, slot.line) in held)
        )
        assert len(found) == len(held) + 1
        ring = style.sizes.terminal_radius
        edges = [(0.0, ring), *found, (card.width - ring, card.width)]
        for before, after in pairwise(edges):
            assert after[0] - before[1] >= style.clear_gap - 1e-6, (name, address, edges)


def test_a_level_card_is_as_long_with_terminals_at_one_end_as_at_both(tmp_path: Path) -> None:
    built = built_card(tmp_path)
    widths = {
        row.symbol.width
        for sheet in ("Inputs", "Outputs")
        for row in sheet_rows(built, PRESETS["us"], sheet)
    }
    assert len(widths) == 1


@pytest.mark.parametrize("name", WIRED)
@STYLES
def test_a_card_that_a_cable_plugs_into_is_a_card_at_every_pin(
    tmp_path: Path, name: str, preset: str
) -> None:
    """The cable leaves some pins of the card free, and no part ends at its commons."""
    built = build_text(tmp_path, PANEL + WIRED[name], "panel.py")[1]
    pages = package(built, PRESETS[preset])
    cards = [
        sym
        for page in pages.pages
        for glyph, sym in zip(page.placed.grid.glyphs, page.placed.glyphs, strict=True)
        if glyph.device == "PLC1"
    ]
    assert cards and {sym.names for sym in cards} == {"card"}


# ── A card of one's own ────────────────────────────────────────────────

HEAD = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
from ferrule.parts import *

Project("Card")
P, N = Rail.supply("P", "N", volts="24vdc")
"""


def board(base: str, parts: str, pins: str) -> str:
    """Return a drawing with block B1 of class *base* on a ZIPLink cable, and one row from its output O1.

    *parts* lists the parts of the class as the entries of a dict, and
    *pins* the pins on its connector.
    """
    return f"""{HEAD}
class Board({base}):
    drawn_as, part, maker, catalog = "block", "BOARD", "X", "own"

    def define(self):
        return super().define() | {{
            {parts},
            "io": Attach(*{pins.split()}, kind="click-20", plug=True,
                         numbers=[str(n) for n in range(1, 21)]),
        }}

with Location("Main"):
    B1 = Board("B1")
    ZL1 = ZL_RTB20("ZL1").mount([ZL_C0_CBL20(), B1])
    H1 = Horn("H1")
with Sheet("S"):
    with power(P, ret=N):
        with wire(B1.out): load(H1)
"""


NUMBERS = range(1, 18)
OUTPUT = '"out": Through("V", "O1", symbol="plc_output", address="Y001"), "c1": Pin("C1"), '
RELAYS = '**{f"r{n}": Contact(no=(f"{n}A", f"{n}B")) for n in range(1, 9)}'
RELAY_PINS = " ".join(f"{n}A {n}B" for n in NUMBERS[:8])
# Each board: its drawing, and where the box of its row and the box over its free pins print
# their names. The first free pin of each has no part, and a part after it has a symbol that is
# no box. The free pins are a card only when a part of theirs has the symbol of one.
BOARDS = {
    "a board with coils and no card symbol": (
        board(
            "Device",
            '"out": Through("V", "O1"), "s1": Pin("S1"), '
            '**{f"k{n}": Load("S1", f"IN{n}") for n in range(1, 18)}',
            "S1 V O1 " + " ".join(f"IN{n}" for n in NUMBERS),
        ),
        ("inside", "inside"),
    ),
    "a card with a fault contact": (
        board(
            "PlcModule",
            OUTPUT + '"fault": Contact(no=("F1", "F2")), '
            '**{f"x{n}": Input(f"X{n}", symbol="plc_input", address=f"X{n:03d}")'
            " for n in range(1, 16)}",
            "C1 V O1 F1 F2 " + " ".join(f"X{n}" for n in NUMBERS[:15]),
        ),
        ("card", "card"),
    ),
    "a card with an input whose relay outputs are contacts": (
        board(
            "PlcModule",
            OUTPUT + '"x1": Input("X1", symbol="plc_input", address="X001"), ' + RELAYS,
            f"C1 V O1 {RELAY_PINS} X1",
        ),
        ("card", "card"),
    ),
    "a card whose free outputs are all contacts": (
        board("PlcModule", OUTPUT + '"nc": Pin("NC"), ' + RELAYS, f"C1 V O1 {RELAY_PINS} NC"),
        ("card", "inside"),
    ),
}


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", BOARDS)
def test_the_free_pins_of_a_board_on_a_cable_are_one_box(
    tmp_path: Path, name: str, way: str
) -> None:
    text, (row, free) = BOARDS[name]
    built = build_text(tmp_path, text, "panel.py")[1]
    pages = package(built, WAYS[way])
    page = pages.pages[0]
    drawn = [
        (len(glyph.parts) or 1, sym.names)
        for glyph, sym in zip(page.placed.grid.glyphs, page.placed.glyphs, strict=True)
        if glyph.device == "B1"
    ]
    # The row draws V and O1. The other 18 pins of the connector are free.
    assert sorted(drawn) == [(1, row), (18, free)]
    assert page_checks.package_faults(built, pages, WAYS[way]) == []


@pytest.mark.parametrize("way", WAYS)
def test_a_part_on_a_row_that_cannot_spread_stays_above_the_card_of_the_free_pins(
    tmp_path: Path, way: str
) -> None:
    # The row ends at X1, which the class draws as a coil. No line leaves it past the card, so a
    # part with the symbol of a card would join the box over the free pins below it.
    text = board(
        "PlcModule",
        OUTPUT + '"x1": Input("X1", symbol="coil"), '
        '**{f"x{n}": Input(f"X{n}", symbol="plc_input", address=f"X{n:03d}")'
        " for n in range(2, 18)}",
        "X1 V O1 " + " ".join(f"X{n}" for n in NUMBERS[1:]) + " C1",
    )
    text = text.replace('H1 = Horn("H1")', 'LS1 = LimitSwitch("LS1")')
    text = text.replace("with wire(B1.out): load(H1)", "with wire(LS1.no): sense(B1.x1)")
    built = build_text(tmp_path, text, "panel.py")[1]
    page = package(built, WAYS[way]).pages[0]
    drawn = [
        (glyph.symbol, len(glyph.parts) or 1, glyph.lines)
        for glyph in page.placed.grid.glyphs
        if glyph.device == "B1"
    ]
    assert drawn == [("coil", 1, 1), ("plc_output", 19, 19)]


MODULE = f"""{HEAD}
class Cpu(PlcModule):
    part, maker, catalog = "CPU", "X", "own"
    x1 = Input("X1", address="X001")
    x2 = Input("X2", address="X002")
    logic = Load("24V", Return("0V"), symbol="plc_power")

with Location("Main"):
    PLC1 = Cpu("PLC1").pin("0V", N)
    LS1, LS2 = LimitSwitch("LS1"), LimitSwitch("LS2")
with Sheet("S"):
    with power(P):
"""
ROWS = (
    "        with wire(LS1.no): sense(PLC1.x1)\n",
    "        with wire(LS2.no): sense(PLC1.x2)\n",
    "        load(PLC1.logic)\n",
)


@pytest.mark.parametrize("way", WAYS)
def test_a_device_with_one_card_symbol_is_a_card_in_any_order_of_its_rows(
    tmp_path: Path, way: str
) -> None:
    said: set[frozenset[str]] = set()
    for n, order in enumerate(permutations(ROWS)):
        built = build_text(tmp_path, MODULE + "".join(order), f"panel{n}.py")[1]
        pages = package(built, WAYS[way])
        put = pages.pages[0].placed
        cards = {i for i, glyph in enumerate(put.grid.glyphs) if glyph.device == "PLC1"}
        assert {put.glyphs[i].names for i in cards} == {"card"}, order
        said.add(
            frozenset(
                entry.text
                for entry in put.entries
                if isinstance(entry.at, AtSlot)
                and entry.at.glyph in cards
                and entry.at.name in ("tag", "pin", "address")
            )
        )
        assert page_checks.package_faults(built, pages, WAYS[way]) == [], order
    assert said == {frozenset({"PLC1", "X1", "X001", "X2", "X002", "24V", "0V"})}


# ── The channels of two pins ───────────────────────────────────────────

# A card on no cable, with channels of two pins and one input of one pin. The fields are the
# number of channels, the thermocouples, and the rows.
CHANNELS = """\
from ferrule import *
from ferrule.device import Each
from ferrule.hardware.generic import *
from ferrule.parts import Input

class Analog(PlcModule):
    part = "ANALOG"
    ch = Each()

    def define(self):
        channels = {
            f"ch[{n}]": Input(f"IN{n}+", f"IN{n}-", symbol="plc_analog_input")
            for n in range(1, %s + 1)
        }
        return super().define() | channels | {"run": Input("RUN", symbol="plc_input")}

P, N = Rail.supply("P", "N")
with Location("Panel"):
    A1 = Analog("A1")
%s    LS1 = LimitSwitch("LS1")
    R1 = ControlRelay("R1").spare("contact")
with Sheet("S"):
%s"""
CHANNEL = "    with power(TH{0}): sense(A1.ch[{0}])\n"
RUN = "    with power(P), wire(LS1.no): sense(A1.run)\n"
RELAY = "    with power(P, ret=N): load(R1)\n"


def channel_card(rows: str) -> str:
    """Return a drawing of *rows*, each `CHANNEL` of which has a thermocouple of its own."""
    count = rows.count("(TH")
    tags = "".join(f'    TH{n} = Thermocouple("TH{n}")\n' for n in range(1, count + 1))
    return CHANNELS % (count, tags, rows)


@pytest.mark.parametrize("way", sorted(WAYS))
def test_channels_of_two_pins_on_rows_that_follow_each_other_are_one_box(way: str) -> None:
    """Point 4 of issue 456: each channel had a box of its own under the tag of the card."""
    one, two, three = map(CHANNEL.format, (1, 2, 3))
    text = channel_card(one + RELAY + two + three + RUN)
    check_grid(text, WAYS[way])
    built = ferrule.build(_record(text))
    assert built.errors == []
    (sheet,) = ladders(built)
    boxes = [g for g in composed(built, sheet, WAYS[way]).glyphs if g.device == "A1"]
    # The name of rail P stands over the row of the last input, so the two boxes stay apart.
    assert [g.part if not g.parts else g.parts for g in boxes] == [
        "ch[1]",
        ("ch[2]", "ch[2]", "ch[3]", "ch[3]"),
        "run",
    ]


@pytest.mark.parametrize("way", sorted(WAYS))
def test_a_page_ends_between_two_channels_and_never_between_the_pins_of_one(way: str) -> None:
    text = channel_card("".join(map(CHANNEL.format, range(1, 23))) + RELAY + RUN)
    # With its 45 terminals on one face, the figure of the card is taller than the page.
    faces = [" ".join(f"IN{n}+ IN{n}-" for n in half) for half in (range(1, 12), range(12, 23))]
    sides = f'    west = "{faces[0]} RUN"\n    east = "{faces[1]}"\n'
    text = text.replace('    part = "ANALOG"\n', f'    part = "ANALOG"\n{sides}')
    check_grid(text, WAYS[way])
    built = ferrule.build(_record(text))
    found = package(built, WAYS[way])
    boxes = [
        [name or "" for name, _ in g.pins]
        for page in found.pages
        for g in page.placed.grid.glyphs
        if g.device == "A1" and g.part != "run"
    ]
    assert len(boxes) > 1
    assert all(pins[0][-1:] == "+" and pins[-1][-1:] == "-" for pins in boxes), boxes
