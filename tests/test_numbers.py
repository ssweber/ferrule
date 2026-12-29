"""Check where the wire numbers of a page stand along their runs (`ferrule.grid.numbers`).

The composed drawings of `tests/test_shapes.py` state what holds on every
page, in each style of `WAYS`, with and without a mark on each wire. Two
drawings that people draw often state the look: the inputs of a PLC, and a
relay ladder. Their loads have one column of numbers.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from itertools import permutations
from pathlib import Path

import pytest
import test_shapes as shapes
from crossed import cross
from test_grid import PUMP, SAMPLED_SHAPES, SHAPES, TUMBLER, ladders
from test_place import picture
from test_strips import build_any
from ways import WAYS

import ferrule
from ferrule import fonts, symbols
from ferrule.built import BuiltProject
from ferrule.grid import numbers
from ferrule.grid import place as placing
from ferrule.grid.layers import AtBox, AtLead, AtWire
from ferrule.grid.overlaps import overlaps
from ferrule.grid.placed import Placed, sides_of, wires
from ferrule.grid.sheet import placed
from ferrule.scene import Box

EPS = 1e-4
MARKS = {"plain": (), "a color": ("WHT/BLU",), "two marks": ("WHT/BLU", "14 AWG")}


@dataclass(frozen=True)
class Lined:
    """A page before and after its numbers are lined up.

    `lines` are the lines and the box sides that the numbers are clear of.
    `stay` holds the glyphs whose numbers went back to their places.
    """

    before: Placed
    after: Placed
    lines: list[Box]
    stay: frozenset[int]


Draw = Callable[[BuiltProject, str], list[Lined]]


@pytest.fixture
def drawn(monkeypatch: pytest.MonkeyPatch) -> Draw:
    """Return a function that places each sheet of a build in a style of `WAYS`."""
    seen: list[Lined] = []

    def recorded(before: Placed, lines: Iterable[Box], stay: Iterable[int]) -> Placed:
        held = Lined(before, before, list(lines), frozenset(stay))
        after = numbers.lined_up(before, held.lines, held.stay)
        # The last call for a page draws it.
        if seen and seen[-1].before is before:
            seen.pop()
        seen.append(replace(held, after=after))
        return after

    monkeypatch.setattr(placing, "lined_up", recorded)

    def pages(built: BuiltProject, way: str) -> list[Lined]:
        seen.clear()
        for sheet in ladders(built):
            placed(built, sheet, WAYS[way])
        return list(seen)

    return pages


def composed(name: str, mark: tuple[str, ...]) -> BuiltProject:
    """Return the build of the shape *name*, with *mark* on each wire."""
    built = ferrule.build(shapes._record(SHAPES[name]))
    return replace(built, wires=tuple(replace(wire, mark=mark) for wire in built.wires))


def places(found: Placed) -> dict[AtLead, float]:
    """Return the middle of each wire number along the lines, without those into a name over several columns."""
    middles = {}
    for put in found.puts:
        at = found.entries[put.entry].at
        if isinstance(at, AtLead) and not found.grid.glyphs[at.glyph].across:
            start, end, _, _ = found.flow.spans(fonts.box(put.texts[0], found.style))
            middles[at] = (start + end) / 2
    return middles


def apart(places: Iterable[float]) -> list[float]:
    """Return *places* in order, with equal ones once. Two sums of the same sizes can differ by a rounding error."""
    found: list[float] = []
    for place in sorted(places):
        if not found or place - found[-1] > EPS:
            found.append(place)
    return found


def astray(found: Placed) -> set[tuple[int, str, str]]:
    """Return the entry and the text of each wire number that isn't clear on its own run, with what is wrong.

    The sides of the boxes come from the page, so this sees a side that
    `lined_up` didn't get.
    """
    st = found.style
    drawn_lines = [found.flow.spans(box) for box, _, _ in wires(found)]
    sides = [
        found.flow.spans(side)
        for put in found.puts
        if isinstance(found.entries[put.entry].at, AtBox)
        for side in sides_of(symbols.ink(list(put.shapes), st))
    ]
    spans = drawn_lines + sides
    faults = set()
    for put in found.puts:
        at = found.entries[put.entry].at
        if not isinstance(at, AtLead) or found.grid.glyphs[at.glyph].across:
            continue
        (text,) = put.texts
        own = found.tracks[found.grid.glyphs[at.glyph].track + at.line].at
        a0, a1, c0, c1 = found.flow.spans(fonts.box(text, st))
        a0, a1 = a0 - st.label_gap + EPS, a1 + st.label_gap - EPS
        # Follow the straight line from the start of the number to its end.
        reached = a0
        for b0, b1, d0, d1 in sorted(drawn_lines):
            if d0 == d1 and abs(d0 - own) < EPS and b0 <= reached + EPS:
                reached = max(reached, b1)
        if reached < a1:
            faults.add((put.entry, text.text, "is not on its run"))
        for b0, b1, d0, d1 in spans:
            hop = st.hop if d0 < own < d1 else 0.0
            if b0 == b1 and d0 <= max(c1, own) and d1 >= min(c0, own) and a0 - hop < b0 < a1 + hop:
                faults.add((put.entry, text.text, "is on a corner, a hop or the side of a box"))
        for other in found.puts:
            mark = found.entries[other.entry].at
            if isinstance(mark, AtWire) and mark.glyph == at.glyph and mark.pin == "in":
                boxes = [symbols.ink(list(other.shapes), st), fonts.box(other.texts[0], st)]
                for b0, _, d0, d1 in map(found.flow.spans, boxes):
                    if d0 <= c1 and d1 >= c0 and b0 < a1:
                        faults.add(
                            (
                                put.entry,
                                text.text,
                                "is on the mark of its wire or of the line beside it",
                            )
                        )
    return faults


def check_clear(page: Lined) -> None:
    """Assert that each number stands on its own run, clear of what is around it.

    In a few narrow places the placement itself leaves a number less room
    than that. Such a number stays where it is.
    """
    assert astray(page.after) <= astray(page.before)
    assert len(overlaps(page.after)) <= len(overlaps(page.before))


def check_moves(page: Lined) -> None:
    """Assert that only the numbers and the marks move, and only along their lines.

    A mark is halfway between its number and what stands before the pin, so it moves half as far.
    """
    old, new = page.before, page.after
    # The bands, the symbols and the size of the page stay.
    assert replace(new, puts=old.puts, leads=old.leads) == old
    assert len(new.puts) == len(old.puts)
    before, after = places(old), places(new)
    for was, now in zip(old.puts, new.puts, strict=True):
        at = old.entries[was.entry].at
        if not isinstance(at, AtLead | AtWire):
            assert now == was
            continue
        (a,), (b,) = was.texts, now.texts
        assert replace(b, x=a.x, y=a.y) == a
        assert new.flow.across(b.x, b.y) == pytest.approx(old.flow.across(a.x, a.y))
        if isinstance(at, AtLead):
            assert new.at(at) == (b.x, b.y)
            continue
        number = AtLead(at.glyph, at.line)
        way = (after[number] - before[number]) / 2 if at.pin == "in" and number in after else 0.0
        if at.pin != "in" or number in after:
            assert new.flow.along(b.x - a.x, b.y - a.y) == pytest.approx(way, abs=EPS)


def check_apart(page: Lined) -> None:
    """Assert that no number can move away from a place less than one grid unit from its own.

    Two such places look like a mistake. A number of a long run stays in its
    column, so only the others can move.
    """
    space, long = page.after.style.grid, numbers._LONG * page.after.style.lead
    middles = places(page.after)
    groups: dict[float, list[numbers._Number]] = {}
    for each in numbers._numbers(page.before, page.lines, page.stay):
        at = page.before.entries[page.before.puts[each.puts[0]].entry].at
        assert isinstance(at, AtLead)
        place = next((c for c in groups if abs(c - middles[at]) < EPS), middles[at])
        groups.setdefault(place, []).append(each)
    for a, b in permutations(groups, 2):
        if abs(a - b) > space - EPS or any(each.run >= long for each in groups[a]):
            continue
        lo, hi = max(each.lo for each in groups[a]), min(each.hi for each in groups[a])
        others = [c for c in groups if c != a]
        spots = [c + way * space for c in others for way in (-1, 1)]
        free = [spot for spot in spots if all(abs(spot - c) > space - EPS for c in others)]
        assert not [spot for spot in free if lo <= spot <= hi], (a, b)


def check_order(page: Lined) -> None:
    """Assert that the order of the entries and of the lines changes nothing."""
    for seed in (1, 2):
        puts, lines = list(page.before.puts), list(page.lines)
        random.Random(seed).shuffle(puts)
        random.Random(seed).shuffle(lines)
        other = numbers.lined_up(replace(page.before, puts=tuple(puts)), lines, page.stay)
        assert picture(other) == picture(page.after)


@pytest.mark.parametrize(
    ("name", "way", "mark"), cross(SAMPLED_SHAPES, {way: way for way in WAYS}, MARKS)
)
def test_the_numbers_of_a_composed_drawing_stand_clear_and_apart(
    name: str, way: str, mark: tuple[str, ...], drawn: Draw
) -> None:
    for page in drawn(composed(name, mark), way):
        check_clear(page)
        check_moves(page)
        check_apart(page)
        check_order(page)


@pytest.mark.parametrize(
    "name",
    [
        "a short on two poles of a breaker, Hypothesis run n3_1_3",
        "a wire that the build names at two places, seed 905",
    ],
)
def test_a_number_never_leaves_the_line_that_starts_at_a_point(name: str, drawn: Draw) -> None:
    """The bar of a point ends at its last line.

    A rounding error can end it just before that line, and the number then
    doesn't see it.
    """
    for page in drawn(composed(name, ()), "iec"):
        check_clear(page)


def test_a_number_goes_back_when_its_mark_meets_the_mark_of_the_line_beside_it(drawn: Draw) -> None:
    """The run into a motor and the run into its earth pin are two runs, and each has a mark.

    When both numbers move, the two marks come too close to each other.
    """
    name = "a ground row through a bank, whose tag stands under the number of a phase"
    (page,) = drawn(composed(name, MARKS["a color"]), "iec")
    assert page.stay
    assert overlaps(numbers.lined_up(page.before, page.lines)) != []
    assert overlaps(page.after) == []


def test_of_two_equal_columns_the_one_nearer_to_the_loads_comes_first() -> None:
    first, middle, last = (
        numbers._Number((k,), (), (lo + hi) / 2, lo, hi, hi - lo)
        for k, (lo, hi) in enumerate([(0.0, 10.0), (8.0, 20.0), (18.0, 30.0)])
    )
    found = numbers._columns([first, middle, last])
    assert [(each.numbers, each.place) for each in found] == [((middle, last), 19), ((first,), 5)]


@pytest.mark.parametrize("way", WAYS)
def test_the_numbers_of_the_examples_stand_clear_and_apart(way: str, drawn: Draw) -> None:
    for path in (TUMBLER, PUMP):
        for page in drawn(ferrule.build(ferrule.record(path)), way):
            check_clear(page)
            check_moves(page)
            check_apart(page)
            check_order(page)


# ── The look of two drawings ──────────────────────────────────────────

HEAD = """\
from ferrule import *
from ferrule.hardware.automationdirect import C0_10DD2E_D, C0_16ND3
from ferrule.hardware.generic import *
with Location("Panel"):
    L, N = Rail.supply("L", neutral="N", volts="120vac")
    PE = Rail.earth("PE")
    PS1 = PowerSupply("PS1", volts_in="120vac", volts_out="24vdc").pin(Earth, PE)
"""

INPUTS = (
    HEAD
    + """\
    P24, N24 = PS1.pos("24vdc"), PS1.neg("0vdc")
    PLC1 = C0_10DD2E_D("PLC1").pin({("C1", "C2", "C0", "0V"): N24, ("V1", "V2", "24vdc"): P24, Earth: PE})
    PLC1.spare(*[f"X{n}" for n in range(1, 9)], *[f"Y{n}" for n in range(1, 7)], "ETH")
    DI1 = C0_16ND3("DI1", cpu=PLC1).pin({("C1", "C2", "C3", "C4"): N24})
    DI1.spare(*[str(n) for n in range(7, 17)])
    LS1, LS2, LS3 = LimitSwitch("LS1", "Front guard closed"), LimitSwitch("LS2"), LimitSwitch("LS3")
    PS2, FS1, TS1 = PressureSwitch("PS2", "Air pressure OK"), FloatSwitch("FS1"), TempSwitch("TS1")
    PB1 = Pushbutton("PB1", "Reset", contacts="NO", color="blue")
with Sheet("Power", show=[PLC1]):
    with power(L, ret=N): load(PS1)
with Sheet("Inputs"):
    with power(P24):
"""
)
INPUT_ROWS = [
    'with wire(LS1.no("21"), LS2.no("22")): sense(DI1.x[1])',
    'with wire(PS2.no("23")): sense(DI1.x[2])',
    'with wire(FS1.no("24")): sense(DI1.x[3])',
    'with wire(TS1.nc("25")): sense(DI1.x[4])',
    'with wire(LS3.no("26")): sense(DI1.x[5])',
    'with wire(PB1("27")): sense(DI1.x[6])',
]
RELAYS = (
    HEAD
    + """\
    CR1, CR2, CR3 = (ControlRelay(f"CR{n}", contacts="NO NC") for n in (1, 2, 3))
    PB1 = Pushbutton("PB1", "Stop", contacts="NC", color="red")
    PB2 = Pushbutton("PB2", "Start", contacts="NO", color="green")
    LS1, FS1 = LimitSwitch("LS1", "Guard closed"), FloatSwitch("FS1", "Tank low")
    PL1, PL2 = PilotLight("PL1", "Running", color="green"), PilotLight("PL2", "Low", color="red")
    PS1.spare("+", "-")
with Sheet("Control"):
    with power(L, ret=N):
        load(PS1)
"""
)
RELAY_ROWS = [
    'with wire(PB1.nc("21"), Or(PB2("22"), CR1.contact[1])): load(CR1)',
    'with wire(CR2.contact[1]("23"), LS1.no("24")): load(CR2)',
    'with wire(CR1.contact[2].nc("25"), CR3.contact[2].nc("26"), FS1.no("27")): load(CR3)',
    'with wire(CR3.contact[1]("28")): load(PL1)',
    'with wire(CR2.contact[2].nc("29")): load(PL2)',
]
LOOKS = {"inputs": (INPUTS, INPUT_ROWS), "relays": (RELAYS, RELAY_ROWS)}


def look(folder: Path, name: str, rows: list[str], way: str, drawn: Draw) -> Lined:
    """Return the page with the rows *rows* of the drawing *name* of `LOOKS`."""
    text = LOOKS[name][0] + "".join(f"        {row}\n" for row in rows)
    built = build_any(folder, text)[1]
    assert not [f for f in built.findings if f.level == "error"]
    return drawn(built, way)[-1]


def by_text(page: Placed) -> dict[tuple[str, str], float]:
    """Return the place of each wire number along the lines, by its glyph and its text."""
    texts = {page.entries[put.entry].at: put.texts for put in page.puts}
    return {
        (page.grid.glyphs[at.glyph].text, texts[at][0].text): place
        for at, place in places(page).items()
    }


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", LOOKS)
def test_the_numbers_into_the_loads_stand_in_one_column(
    tmp_path: Path, name: str, way: str, drawn: Draw
) -> None:
    page = look(tmp_path, name, LOOKS[name][1], way, drawn)
    grid = page.after.grid
    before, after = places(page.before), places(page.after)
    loads = [at for at in after if grid.glyphs[at.glyph].column == grid.end]
    assert len(loads) >= len(LOOKS[name][1])
    assert len(apart(after[at] for at in loads)) == 1
    # The middles of their runs are in more places.
    assert len(apart(before[at] for at in loads)) > 1
    assert len(apart(after.values())) < len(apart(before.values()))


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", LOOKS)
def test_the_order_of_the_rows_moves_no_number_along_its_line(
    tmp_path: Path, name: str, way: str, drawn: Draw
) -> None:
    rows = list(LOOKS[name][1])
    want = by_text(look(tmp_path, name, rows, way, drawn).after)
    for seed in (1, 2, 3):
        random.Random(seed).shuffle(rows)
        assert by_text(look(tmp_path, name, rows, way, drawn).after) == pytest.approx(want)


ONE_LONG_ROW = [
    'with wire(PB1.nc("21"), LS1.no("24"), FS1.no("27"), PB2("22"), CR1.contact[1]("23"), '
    'CR2.contact[1]("28"), CR3.contact[1]("30")): load(CR1)',
    'with wire(CR1.contact[2].nc("25")): load(CR2)',
    'with wire(CR2.contact[2].nc("29")): load(CR3)',
    'with wire(CR3.contact[2].nc("26")): load(PL1)',
    "load(PL2)",
]


@pytest.mark.parametrize("way", WAYS)
def test_a_row_with_many_parts_pulls_no_number_out_of_the_middle_half_of_its_run(
    tmp_path: Path, way: str, drawn: Draw
) -> None:
    page = look(tmp_path, "relays", ONE_LONG_ROW, way, drawn)
    before, after = places(page.before), places(page.after)
    for each in numbers._numbers(page.before, page.lines):
        at = page.before.entries[page.before.puts[each.puts[0]].entry].at
        assert isinstance(at, AtLead)
        assert abs(after[at] - before[at]) <= each.run / 4 + EPS
    # The run into CR1 is too short for the column of the others, so its number stands alone.
    found = by_text(page.after)
    column = apart(found[at] for at in (("CR2", "25"), ("CR3", "29"), ("PL1", "26")))
    assert len(column) == 1
    assert len(apart([*column, found["CR1", "30"]])) == 2
