"""The rules that place the texts of a page, each on a level page and on an upright one.

Most tests draw `DRAWN`, a symbol of two lines, and read its slots. They
measure along the lines and across them, so one assertion serves both
pages. A test that names one flow checks an entry of the table, where the
two pages differ.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from itertools import combinations
from typing import Any, cast, get_args

import pytest
from ways import directed, reading

from ferrule import fonts
from ferrule.drawing import Drawing, Names, Pin, Slot, SlotName, core_slash, stub_pin, turned
from ferrule.flow import LEVEL, UPRIGHT, WAY, Flow
from ferrule.labels import LABELS, STACK, name_slots
from ferrule.scene import Box, Line, Rect, Side, Text
from ferrule.style import STYLE, LabelStyle, Look, Style, Type, looked
from ferrule.symbols import Symbol

FLOWS = pytest.mark.parametrize("flow", [LEVEL, UPRIGHT], ids=["level", "upright"])
SETTINGS = pytest.mark.parametrize("side", ["left", "right"])
"""Each value of `Style.labels.upright_pins`."""

READS = pytest.mark.parametrize(
    ("flow", "along"),
    [(LEVEL, True), (UPRIGHT, True), (UPRIGHT, False)],
    ids=["level", "upright", "upright-level-names"],
)
"""Each flow, and whether the table turns the pin names (`TextLevel.along`). Every text of a level page is level."""

DRAWN = Drawing(
    shapes=(Rect(0, -6, 60, 30), Line(0, 0, 60, 0), Line(0, 18, 60, 18)),
    box=Box(0, -6, 60, 30),
    width=60,
    pins=(
        Pin("in", 0, 0, 0, WAY["left"]),
        Pin("in", 1, 0, 18, WAY["left"]),
        Pin("out", 0, 60, 0, WAY["right"]),
        Pin("out", 1, 60, 18, WAY["right"]),
    ),
    leads={"earth": Line(30, 24, 30, 28), "return": Line(30, 24, 30, 28)},
)
"""A symbol as its author writes it. It states no place for a text and no way of the page."""

PINS = {(pin.name, pin.line): pin for pin in DRAWN.pins}


def styled(**texts: str) -> Style:
    return replace(STYLE, labels=LabelStyle(**cast(Any, texts)))


def slots(flow: Flow, names: Names = "outside", style: Style = STYLE) -> tuple[Slot, ...]:
    return LABELS[flow].slots(turned(replace(DRAWN, names=names), directed(style, flow)), style)


def spans(flow: Flow, slot: Slot, text: str = "A1") -> tuple[float, float, float, float]:
    """Return where *text* at *slot* starts and ends along the lines, and then across them.

    The box of a level text goes from the baseline to one text size above it.
    A turned text has the box of its font, from its ascent to its descent.
    """
    if slot.angle:
        return flow.spans(
            fonts.text_box(slot.x, slot.y, text, slot.font, slot.anchor, STYLE, slot.angle)
        )
    box = fonts.text_box(slot.x, slot.y, text, slot.font, slot.anchor, STYLE)
    size = STYLE.types[slot.font].size
    return flow.spans(Box(box.x, slot.y - size, box.w, size))


def by_name(found: Sequence[Slot]) -> dict[SlotName, Slot]:
    return {slot.name: slot for slot in found}


# ── Lines ──────────────────────────────────────────────────────────────


def test_each_flow_has_rules_for_its_labels() -> None:
    assert set(LABELS) == {LEVEL, UPRIGHT}


def test_a_wire_number_stands_over_a_level_line_and_right_of_an_upright_one() -> None:
    over = LABELS[LEVEL].number(30, 4, "12", STYLE)
    assert (over.x, over.anchor, over.angle) == (30, "middle", 0)
    assert over.y < 4
    beside = LABELS[UPRIGHT].number(30, 4, "12", STYLE)
    assert (beside.y, beside.anchor, beside.angle) == (30, "middle", -90)
    assert beside.x > 4


def test_only_an_upright_page_needs_room_for_the_labels_before_a_symbol() -> None:
    assert LABELS[LEVEL].room(STYLE) == 0
    assert LABELS[UPRIGHT].room(STYLE) == STYLE.label_room


def test_a_comment_starts_beside_a_level_row_and_is_centered_under_an_upright_one() -> None:
    """The comments start at 0 along the lines, and the line of the row runs at 0 across them."""
    for flow in (LEVEL, UPRIGHT):
        x, y, anchor = LABELS[flow].comment(STYLE)
        box = fonts.box(Text(x, y, "Pump running", "note", anchor), STYLE)
        if flow == LEVEL:
            assert box.x == 0 and box.y < 0 < box.y + box.h
        else:
            assert box.x + box.w / 2 == pytest.approx(0) and box.y >= 0


def test_the_comments_are_near_level_rows_and_at_the_foot_of_an_upright_page() -> None:
    assert LABELS[LEVEL].commented(30, 40) == 30
    assert LABELS[UPRIGHT].commented(30, 40) == 40
    # The lists reach so far down that the foot of the page has no room left.
    assert LABELS[UPRIGHT].commented(50, 40) == 50


@SETTINGS
def test_a_number_that_reads_level_stands_beside_its_line_at_the_middle_of_its_run(
    side: str,
) -> None:
    style = reading(styled(upright_pins=side), number=False)
    found = LABELS[UPRIGHT].number(30, 4, "12", style)
    assert found.angle == 0 and found.y == pytest.approx(30 + style.types["number"].size / 3)
    if side == "left":
        assert (found.anchor, found.x) == ("start", 4 + style.label_gap)
    else:
        assert (found.anchor, found.x) == ("end", 4 - style.label_gap)


# ── The texts of a symbol ──────────────────────────────────────────────


@FLOWS
@pytest.mark.parametrize("names", get_args(Names))
def test_a_drawing_gets_the_same_slots_on_both_pages(flow: Flow, names: Names) -> None:
    found = slots(flow, names)
    stack = [name for group in STACK[names] for name in group]
    assert {s.name for s in found} - {"pin", "address", "strip", "screw"} == set(stack)
    assert sorted((s.name, s.pin or "", s.line) for s in found) == sorted(
        (s.name, s.pin or "", s.line) for s in slots(LEVEL, names)
    )


@READS
@SETTINGS
def test_a_pin_name_stands_off_the_end_of_its_line_and_beside_it(
    flow: Flow, along: bool, side: str
) -> None:
    style = reading(styled(upright_pins=side), pin=along)
    # The names stand under a level line, and on the side that the style says by an upright one.
    after = flow == LEVEL or side == "right"
    found = [s for s in slots(flow, style=style) if s.name == "pin"]
    assert len(found) == 4
    for slot in found:
        assert slot.pin is not None
        assert slot.angle == (-90 if flow == UPRIGHT and along else 0)
        pin = PINS[slot.pin, slot.line]
        start, end, first, last = spans(flow, slot)
        gap = style.pin_gap
        assert pin.x - end == pytest.approx(gap) if pin.name == "in" else start - 60 == gap
        assert (first - pin.y if after else pin.y - last) == pytest.approx(gap)


@READS
def test_a_pin_name_inside_a_box_stands_in_from_its_pin(flow: Flow, along: bool) -> None:
    found = [s for s in slots(flow, "inside", reading(STYLE, pin=along)) if s.name == "pin"]
    assert len(found) == 6
    for slot in found:
        start, end, first, last = spans(flow, slot)
        line = 18 * slot.line
        if slot.pin is None:
            assert (start + end) / 2 == pytest.approx(30, abs=STYLE.types["pin"].size / 5)
        elif slot.pin == "in":
            assert start == pytest.approx(STYLE.text_gap)
        else:
            assert 60 - end == pytest.approx(STYLE.text_gap)
        # No ink runs through the box in either direction.
        assert first < line < last
        if slot.angle:
            # The middle of a letter is a third of its size from the baseline.
            assert slot.x == pytest.approx(line + STYLE.types["pin"].size / 3)
        elif flow == UPRIGHT:
            assert (first + last) / 2 == pytest.approx(line)


@pytest.mark.parametrize("along", [True, False], ids=["turned", "level"])
@pytest.mark.parametrize("size", [6, 10, 20])
def test_a_large_pin_name_at_the_foot_of_a_box_stands_off_the_end_of_its_line(
    size: float, along: bool
) -> None:
    style = replace(STYLE, types=replace(STYLE.types, pin=Type(size, along=along)))
    found = [s for s in slots(UPRIGHT, "inside", style) if s.pin == "out"]
    assert len(found) == 2
    for slot in found:
        box = fonts.text_box(slot.x, slot.y, "gy", slot.font, slot.anchor, style, slot.angle)
        # The line ends 60 along the symbol.
        assert box.y + box.h <= 60 + 1e-9


@READS
@SETTINGS
def test_a_split_terminal_has_its_strip_before_its_line_and_its_screw_after_it(
    flow: Flow, along: bool, side: str
) -> None:
    style = reading(styled(terminals="split", upright_pins=side), pin=along)
    found = by_name(slots(flow, "marking", style))
    # The strip names a part, so only the screw turns.
    assert found["strip"].angle == 0
    assert found["screw"].angle == (-90 if flow == UPRIGHT and along else 0)
    assert spans(flow, found["strip"])[3] == pytest.approx(-6 - STYLE.pin_gap)
    assert spans(flow, found["screw"])[2] == pytest.approx(24 + STYLE.pin_gap)


@READS
@SETTINGS
def test_a_joined_terminal_prints_one_text_on_one_of_those_two_places(
    flow: Flow, along: bool, side: str
) -> None:
    style = reading(styled(upright_pins=side), pin=along)
    split = by_name(
        slots(flow, "marking", replace(style, labels=replace(style.labels, terminals="split")))
    )
    found = by_name(slots(flow, "marking", style))
    assert found["strip"] == replace(found["screw"], name="strip", into="screw")
    at = "strip" if flow == LEVEL or side == "left" else "screw"
    if flow == UPRIGHT and along:
        # The one text turns as the screw does. It stands as far from the terminal.
        one, apart = (spans(flow, slot) for slot in (found["screw"], split[at]))
        near = 3 if at == "strip" else 2
        assert one[near] == pytest.approx(apart[near])
        assert (found["screw"].anchor, found["screw"].y, found["screw"].angle) == (
            "middle",
            30,
            -90,
        )
        return
    assert (found["screw"].x, found["screw"].y) == (split[at].x, split[at].y)


@READS
def test_the_word_at_a_spare_core_stands_past_the_end_of_its_stub(flow: Flow, along: bool) -> None:
    style = reading(STYLE, pin=along)
    cable = replace(
        DRAWN, names="cable", pins=(PINS["in", 0], Pin("spare", 1, 60, 18, WAY["right"]))
    )
    found = LABELS[flow].slots(turned(cable, directed(style, flow)), style)
    (slot,) = [s for s in found if s.pin == "spare"]
    start, _, first, last = spans(flow, slot)
    assert start == 60 + STYLE.pin_gap and first < 18 < last
    # Each core has a marking too, the spare one included.
    assert [s.line for s in found if s.name == "pin" and s.pin is None] == [0, 1]


@READS
@SETTINGS
def test_the_marking_of_a_core_stands_clear_of_its_line_and_its_slash(
    flow: Flow, along: bool, side: str
) -> None:
    style = directed(reading(styled(upright_pins=side), pin=along), flow)
    cable = replace(DRAWN, names="cable")
    found = LABELS[flow].slots(turned(cable, directed(style, flow)), style)
    sizes, slash = style.sizes, core_slash(60, style)
    cores = [s for s in found if s.name == "pin"]
    assert len(cores) == 2
    for slot in cores:
        line = 18 * slot.line
        start, end, first, last = spans(flow, slot, "BK")
        if flow == LEVEL:
            # Over its line, past the slash.
            assert last <= line - style.pin_gap
            assert start == pytest.approx(slash + sizes.core_slash_half + style.pin_gap)
            continue
        if along:
            # Beside its line, on the side of the pin names, just past the slash.
            assert start == pytest.approx(slash + sizes.core_slash_half + style.pin_gap)
            assert (line - last if side == "left" else first - line) == pytest.approx(style.pin_gap)
            continue
        # Beside the slash, on the side of the pin names.
        assert start < slash < end
        gap = sizes.core_slash_rise + style.pin_gap
        assert (line - last if side == "left" else first - line) == pytest.approx(gap)


def test_the_stack_stands_over_and_under_a_level_symbol() -> None:
    found = by_name(slots(LEVEL))
    assert found["tag"].grow == "up" and found["tag"].y == -6 - STYLE.label_gap
    # The names of the pins do not count, because the symbol does not know their texts. The stack
    # moves down under them later (`Symbol.cleared()`).
    under = found["description"]
    top = fonts.text_box(under.x, under.y, "Door", under.font, under.anchor, STYLE).y
    assert top == pytest.approx(24 + STYLE.label_gap)
    assert found["description"].clear == found["refs"].clear == ("pin",)
    assert found["refs"].after == "description"
    assert {found[name].x for name in ("tag", "description", "refs")} == {30}


@SETTINGS
def test_the_stack_stands_left_of_an_upright_symbol(side: str) -> None:
    found = by_name(slots(UPRIGHT, style=styled(upright_pins=side)))
    assert [found[n].after for n in ("tag", "description", "refs")] == [None, "tag", "description"]
    for name in ("tag", "description", "refs"):
        slot = found[name]
        assert (slot.anchor, slot.x) == ("end", -6 - STYLE.label_gap)
        # The pin names stand between the stack and the symbol only when they stand on the left.
        assert slot.clear == (("pin",) if side == "left" else ())


@FLOWS
@pytest.mark.parametrize("size", [6, 10])
def test_a_box_prints_its_tag_and_a_pin_where_its_tag_goes_at_its_own_size(
    flow: Flow, size: float
) -> None:
    style = replace(STYLE, types=replace(STYLE.types, port=Type(size)))
    found = by_name(slots(flow, "inside", style))
    tag, port = found["tag"], found["port"]
    assert (port.x, port.anchor, port.grow) == (tag.x, tag.anchor, tag.grow)
    if flow == LEVEL:
        # The two stand on one baseline over the box.
        assert port.y == tag.y
    else:
        # The tops of the two are level with the top of the box.
        assert port.y - size == tag.y - style.types.tag.size
    # The references stand under the text that the box prints.
    sym = Symbol((), Box(0, 0, 1, 1), 1, (), slots(flow, "inside", style), names="inside")
    refs = found["refs"]
    under = [sym.baseline(refs, {name: 1}, style) - refs.y for name in ("tag", "port")]
    sizes = [style.types.tag.size, size]
    assert under == pytest.approx(
        [0, 0] if flow == LEVEL else [each + style.text_gap for each in sizes]
    )


@pytest.mark.parametrize("side", list(WAY))
@pytest.mark.parametrize("beside", [False, True])
def test_a_name_and_its_references_stand_one_gap_from_the_edge_of_the_marks(
    side: Side, beside: bool
) -> None:
    rail, refs = sorted(name_slots(side, (40, 50), STYLE, beside), key=lambda s: s.name)
    dx, dy = WAY[side]
    for slot in (rail, refs):
        start, end, first, last = spans(LEVEL, slot, "15")
        if dx:
            assert (start - 40 if dx > 0 else 40 - end) == pytest.approx(STYLE.label_gap)
        else:
            assert (first - 50 if dy > 0 else 50 - last) == pytest.approx(STYLE.label_gap)
    # The name grows away from the lines, so over them it follows the references.
    assert (rail.after, refs.after) == (("refs", None) if side == "top" else (None, "rail"))
    assert refs.beside == (beside and dx != 0)


@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize("beside", [False, True])
def test_the_references_beside_the_lines_start_on_the_baseline_of_the_name(
    side: Side, beside: bool
) -> None:
    # The presets print the two in one size, so a style with larger references shows the rule.
    large = replace(STYLE.types.xref, size=2 * STYLE.types.rail.size)
    style = replace(STYLE, types=replace(STYLE.types, xref=large))
    rail, refs = sorted(name_slots(side, (40, 50), style, beside), key=lambda s: s.name)
    assert (rail.name, refs.name) == ("rail", "refs")
    assert refs.y == rail.y == 50 + style.types.rail.size / 3


# ── Stubs and plugs ────────────────────────────────────────────────────


@FLOWS
def test_the_names_at_a_stub_stand_before_it_and_past_its_end(flow: Flow) -> None:
    drawing = turned(DRAWN, directed(STYLE, flow))
    stub = LABELS[flow].stub(drawing, "return", slots(flow), directed(STYLE, flow))
    assert stub is not None and stub.name is not None and stub.pin is not None
    _, end, first, _ = spans(flow, stub.pin)
    # Beside a stub that runs down, and over one that runs to the right.
    low = fonts.text_box(0, 0, "", "pin", style=STYLE)
    gap = {LEVEL: STYLE.line_clear, UPRIGHT: STYLE.pin_gap + low.y + low.h}[flow]
    assert 30 - end == pytest.approx(gap) and first == pytest.approx(28 + STYLE.pin_gap)
    start, end, first, _ = spans(flow, stub.name, "0V")
    assert start < 30 < end
    assert first == pytest.approx(28 + STYLE.earth_stub + STYLE.label_gap)
    assert stub.mark is None


@FLOWS
def test_a_text_at_an_earth_mark_stands_right_of_it_at_the_middle_of_its_height(flow: Flow) -> None:
    drawing = turned(DRAWN, directed(STYLE, flow))
    stub = LABELS[flow].stub(drawing, "earth", slots(flow), directed(STYLE, flow))
    assert stub is not None and stub.mark is not None and stub.name is None
    reach, half = STYLE.earth_extent
    (x, y), (w, h) = flow.xy(30 - half, 28 + STYLE.earth_stub), flow.xy(2 * half, reach)
    assert stub.mark.x == pytest.approx(x + w + STYLE.label_gap)
    assert stub.mark.y - STYLE.types["rail"].size / 3 == pytest.approx(y + h / 2)


def test_a_stub_moves_the_texts_under_a_level_symbol_and_none_beside_an_upright_one() -> None:
    level = turned(DRAWN, directed(STYLE, LEVEL))
    back = LABELS[LEVEL].stub(level, "return", slots(LEVEL), STYLE)
    assert back is not None and back.name is not None and back.description is not None
    assert back.description.y > back.name.y and back.refs.after == "description"
    earth = LABELS[LEVEL].stub(level, "earth", slots(LEVEL), STYLE)
    assert earth is not None and earth.description is not None
    # Pin "out" is beside the symbol, so the texts go under the earth mark.
    foot = 28 + STYLE.earth_stub + STYLE.earth_extent[0] + STYLE.label_gap
    size = STYLE.types["description"].size
    assert (earth.description.x, earth.description.anchor) == (30, "middle")
    assert earth.description.y - size == pytest.approx(foot) and earth.refs.after == "description"
    # With no pin "out", they go beside the symbol.
    last = replace(level, pins=tuple(pin for pin in level.pins if pin.name != "out"))
    earth = LABELS[LEVEL].stub(last, "earth", slots(LEVEL), STYLE)
    assert earth is not None and earth.description is not None
    assert (earth.description.x, earth.description.anchor) == (60 + STYLE.label_gap, "start")
    for name in ("earth", "return"):
        style = directed(STYLE, UPRIGHT)
        found = LABELS[UPRIGHT].stub(turned(DRAWN, style), name, slots(UPRIGHT), style)
        assert found is not None
        kept = by_name(slots(UPRIGHT))
        assert (found.description, found.refs) == (kept["description"], kept["refs"])


@FLOWS
@pytest.mark.parametrize("texts", [(6, 7, 8), (11, 12, 13)])
def test_the_name_of_a_pin_stands_clear_of_its_stub(
    flow: Flow, texts: tuple[float, float, float]
) -> None:
    style = directed(looked(STYLE, Look(texts=texts)), flow)
    drawing = turned(DRAWN, style)
    for name, lead in drawing.leads.items():
        stub = LABELS[flow].stub(drawing, name, slots(flow, style=style), style)
        assert stub is not None and stub.pin is not None
        pin, slot = stub_pin(name, lead, style), stub.pin
        box = fonts.text_box(slot.x, slot.y, "PE", slot.font, slot.anchor, style)
        end, line = {LEVEL: (box.x + box.w, pin.x), UPRIGHT: (box.y + box.h, pin.y)}[flow]
        assert end < line - style.pens["line"].width / 2


@READS
def test_the_name_of_a_pin_on_a_line_moves_out_past_its_plugs(flow: Flow, along: bool) -> None:
    drawing = turned(DRAWN, directed(STYLE, flow))
    stubs = [stub_pin(name, lead, directed(STYLE, flow)) for name, lead in drawing.leads.items()]
    style = reading(STYLE, pin=along)
    moved = {p.name: LABELS[flow].plugged(p, 2, 7, style) for p in (*drawing.pins, *stubs)}
    # A level name that moves up the page rises by the depth of a descender too, so its whole
    # text stands over the chevrons. A turned name has its start there, and no descender.
    low = fonts.text_box(0, 0, "", "pin", style=STYLE)
    rise = low.y + low.h
    assert rise > 0
    up = -7 if along else -7 - rise
    assert moved["in"] == pytest.approx({LEVEL: (-7, 0), UPRIGHT: (0, up)}[flow])
    assert moved["out"] == flow.xy(7, 0)
    # Beside a stub that runs down, the names move down with the plugs. Over a stub that runs
    # to the right, they rise clear of the chevrons. The gap without a plug has the room for a
    # descender already.
    assert moved["return"] == moved["earth"]
    assert moved["return"] == pytest.approx({LEVEL: (0, 7), UPRIGHT: (0, -2)}[flow])


@READS
@SETTINGS
@pytest.mark.parametrize("names", ["outside", "inside", "marking"])
def test_no_two_texts_of_a_drawing_overlap(
    flow: Flow, along: bool, side: str, names: Names
) -> None:
    drawing = turned(replace(DRAWN, names=names), directed(STYLE, flow))
    style = reading(styled(upright_pins=side), pin=along)
    found = LABELS[flow].slots(drawing, style)
    boxes = [
        (s, fonts.text_box(s.x, s.y, "A1", s.font, s.anchor, style, s.angle))
        for s in found
        # The strip of a joined terminal prints in its screw. The stack stands clear of the pin
        # names when the sheet knows their widths.
        if s.into is None and s.after is None and not s.clear
    ]
    for (a, p), (b, q) in combinations(boxes, 2):
        apart = p.x + p.w <= q.x or q.x + q.w <= p.x or p.y + p.h <= q.y or q.y + q.h <= p.y
        assert apart, (a, b)
