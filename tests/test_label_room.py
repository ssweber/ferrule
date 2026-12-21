"""Each text of a page has room, and the page reports each one that has none.

The first tests are one rule for each fault, over the composed drawings in
each style of `STYLES`. `page_checks.room_faults()` reads the pages, and
not the sizes that the placement worked out. The tests after them turn off
one part of the placement and check that the rules find the fault.
"""

from __future__ import annotations

from dataclasses import replace
from itertools import pairwise
from typing import Any, Literal, cast

import page_checks
import pytest
import test_shapes as shapes
from anchored import astray
from crossed import cross, usual
from test_cable_drawing import DRAWINGS as CABLES
from test_cable_drawing import GOOD, PANEL, PLUGS, WIRED
from ways import STYLES, WAYS

import ferrule
from ferrule import figures, fonts, labels, symbols
from ferrule.built import BuiltProject
from ferrule.flow import UPRIGHT
from ferrule.grid.cells import CUT_KINDS, fixed_tracks
from ferrule.grid.layers import AtSlot
from ferrule.grid.page import Package, package
from ferrule.grid.place import Placed, _Placer, overlaps
from ferrule.scene import Text
from ferrule.style import Style, Type

# Two rows of one part of a CPU, whose two pins have long names.
LONG_NAMES = """
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Group, Through
class Card(Device):
    drawn_as = "block"
    part = "X"
    a = Through("PERMISSIVESUPPLY", "PERMISSIVEOUT1")
    b = Through("PERMISSIVESUPPLY", "PERMISSIVEOUT2")
    outs = Group("a", "b", common="PERMISSIVESUPPLY")
P, N = Rail.supply("P", "N")
with Location("Main"):
    K1 = Card("K1").pin("PERMISSIVESUPPLY", P)
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("One"):
    with power(P, ret=N):
        with wire(K1.a): load(R1)
        with wire(K1.b): load(R2)
"""

SPARES = "two of four cores, and two spares"
LONG_SPARE = "a spare core with a long marking"

COMPOSED: list[Any] = [
    *(case for case in cast(list[Any], shapes._cases()) if usual(case)),
    *(
        pytest.param(text, id=name)
        for name, text in {
            **CABLES,
            **GOOD,
            **{name: PANEL + rows for name, rows in WIRED.items()},
            "a ZIPLink": PLUGS,
            "long names": LONG_NAMES,
        }.items()
    ),
]


def build(text: str) -> BuiltProject:
    return ferrule.build(shapes._record(text))


def faults(built: BuiltProject, pages: Package) -> list[str]:
    """Return each text of *pages* that has no room and each reference that stands by another symbol.

    The tag of a symbol that starts on an inner line may stand on
    something, because only a text that names one line has room there.
    The page must report it (`page_checks.room_faults`).
    """
    found = [*page_checks.room_faults(built, pages), *page_checks.chevron_faults(pages)]
    for page in pages.pages:
        found += [
            f"{each.text.text!r} has no room on page {page.label}"
            for each in overlaps(page.placed)
            if not (each.tight and each.text.role == "tag")
        ]
        for figure in page.figures:
            found += figures.crowded(figure, page.placed.style)
    # Where a reference stands on a drawing that the build rejects needs no rule.
    if not any(f.level == "error" for f in built.findings):
        found += [each for page in pages.pages for each in astray(page.placed)]
    return found


@pytest.mark.parametrize(("text", "name"), cross(COMPOSED, {n: n for n in STYLES}))
def test_each_text_of_a_composed_drawing_has_room_or_a_warning(text: str, name: str) -> None:
    """Only the texts of a whole symbol can stand on something, where the symbol starts on an inner line.

    A text that names one line always has room: the name of a pin, the
    marking of a core or of a terminal, a wire number, the name of a point
    and a reference.
    """
    built = build(text)
    assert faults(built, package(built, STYLES[name])) == []


def spacing(placed: Placed, tag: str) -> list[float]:
    """Return the space between each two lines of the glyph that prints *tag*, in points."""
    index = next(
        at.glyph
        for put in placed.puts
        if isinstance(at := placed.entries[put.entry].at, AtSlot)
        if tag in [text.text for text in put.texts]
    )
    glyph = placed.grid.glyphs[index]
    lines = placed.tracks[glyph.track : glyph.track + glyph.lines]
    return [round(b.at - a.at, 6) for a, b in pairwise(lines)]


@pytest.mark.parametrize("name", WAYS)
def test_a_long_name_spreads_only_the_lines_that_it_stands_between(name: str) -> None:
    """The marking of the last spare stands between the last two lines of the cable, upright.

    The other lines of the cable keep their places. On a level page the
    marking stands over its own line, so it moves no line.
    """
    style = WAYS[name]
    (short,) = package(build(CABLES[SPARES]), style).pages
    (long,) = package(build(CABLES[SPARES].replace('"GN"', '"GREEN/YELLOW"')), style).pages
    before, after = spacing(short.placed, "W1"), spacing(long.placed, "W1")
    assert before[:-1] == after[:-1]
    if name in ("iec", "us-upright"):
        assert after[-1] > before[-1]
    else:
        assert after[-1] == before[-1]


# ── The names at a page cut ───────────────────────────────────────────

LONG_ROWS = {
    "a wire that the build names at two places, seed 361": 4,
    "a wire that the build names at two places, seed 529": 6,
    "a row with no body that does not fit below the rows around it, from Hypothesis": 8,
    "a rail chains past a page that draws it only under names, Hypothesis": 8,
    "a down arrow toward a page that sets the rest of its block aside, Hypothesis": 4,
    "a row set aside on a later page on the 6 pt grid for references that the layout does not "
    "print, Hypothesis": 8,
}
"""Drawings with a row longer than an upright page, and the pages that each takes in the `iec` preset.

Level names at the cuts spread the lines, and each drawing then took at
least two pages more.
"""

SHAPES: dict[str, str] = {str(case.id): case.values[0] for case in cast(list[Any], shapes._cases())}


def ends_of_cuts(page: Placed) -> list[tuple[int, Text, Text]]:
    """Return the glyph, the name and the reference of each end of a page cut on *page*."""
    texts: dict[int, dict[str, Text]] = {}
    for put in page.puts:
        at = page.entries[put.entry].at
        if isinstance(at, AtSlot) and page.grid.glyphs[at.glyph].kind in CUT_KINDS:
            (text,) = put.texts
            texts.setdefault(at.glyph, {})[at.name] = text
    return [(index, held["rail"], held["refs"]) for index, held in sorted(texts.items())]


@pytest.mark.parametrize("numbers", ["turned", "level"])
@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("name", LONG_ROWS)
def test_the_name_and_the_reference_at_a_cut_turn_with_an_upright_line(
    name: str, way: str, numbers: Literal["turned", "level"]
) -> None:
    """They read from the bottom up where the line runs up or down and the wire numbers are turned.

    Both then stand past the end of the line and in line with it, with the
    name next to the line. The name at a level line is level on every page.
    """
    style = replace(WAYS[way], labels=replace(WAYS[way].labels, upright_numbers=numbers))
    seen: set[tuple[str, float]] = set()
    for page in package(build(SHAPES[name]), style).pages:
        put = page.placed
        for index, text, ref in ends_of_cuts(put):
            glyph = put.grid.glyphs[index]
            (side,) = (put.flow.face(s) for s in put.grid.cells[glyph.track, glyph.column].sides)
            turns = side in ("top", "bottom") and put.flow == UPRIGHT and numbers == "turned"
            assert (text.angle, ref.angle) == ((-90, -90) if turns else (0, 0))
            assert ref.text.startswith("(")
            seen.add((side, text.angle))
            if not turns:
                continue
            x, _ = put.middle(glyph.track, glyph.column)
            first, second, mark = fonts.box(text, style), fonts.box(ref, style), put.glyphs[index]
            for box in (first, second):
                assert box.x < x < box.x + box.w
            if side == "top":
                # The line comes from above, so the texts stand under its arrow.
                assert mark.box.y + mark.box.h < first.y < first.y + first.h < second.y
            else:
                assert second.y + second.h < first.y < first.y + first.h < mark.box.y
    if way in ("iec", "us-upright"):
        angle = -90 if numbers == "turned" else 0
        assert {("top", angle), ("bottom", angle)} <= seen


@pytest.mark.parametrize("name", LONG_ROWS)
def test_a_cut_moves_no_line_of_an_upright_page(name: str) -> None:
    """The lines of a page stand as far apart as on the whole sheet, and the drawing needs no page for names."""
    pages = package(build(SHAPES[name]), STYLES["iec"]).pages
    assert len(pages) <= LONG_ROWS[name]
    count = 0
    for page in pages:
        tracks, fixed = page.placed.tracks, fixed_tracks(page.placed.grid)
        for t, track in enumerate(page.placed.grid.tracks):
            if fixed[t] and track.pitch:
                count += 1
                assert tracks[t].at - tracks[t - 1].at == pytest.approx(track.pitch)
    assert count or not any(track.kind == "line" for p in pages for track in p.placed.grid.tracks)


# ── Each part of the rule, turned off ─────────────────────────────────


def flat(self: _Placer) -> list[float]:
    """Return the gaps of the tracks as they are."""
    return self.gap


def plain(self: _Placer, index: int) -> Style:
    """Return the style of the page for each symbol."""
    return self.st


def test_the_page_names_two_pin_names_that_have_no_room(monkeypatch: pytest.MonkeyPatch) -> None:
    """The two names of one line of a level box are no fixed space apart, and the page names them too."""
    built = build(LONG_NAMES)
    monkeypatch.setattr(_Placer, "_look", plain)
    pages = package(built, STYLES["us"])
    said = [f.problem for f in pages.findings if f.code == "page-crowded"]
    assert 'on page 2, "PERMISSIVESUPPLY" stands on "PERMISSIVEOUT1"' in said
    # It names a text on the ink of its own symbol too, which is the edge of the box here.
    assert 'on page 2, "PERMISSIVEOUT2" stands on the symbol of K1' in said
    assert any("stands outside its box" in each for each in faults(built, pages))


CUSTOM = """
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Group, Through
class Card(Device):
    drawn_as = "block"
    part = "X"
    west = "SUPPLY"
    east = "OUT1 OUT2"
    a = Through("SUPPLY", "OUT1")
    b = Through("SUPPLY", "OUT2")
P, N = Rail.supply("P", "N")
with Location("Main"):
    K1 = Card("K1").pin("SUPPLY", P)
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("One"):
    with power(P, ret=N):
        with wire(K1.a): load(R1)
        with wire(K1.b): load(R2)
"""


def test_the_page_names_two_texts_of_a_figure_that_have_no_room() -> None:
    """The terminals of a figure stand a fixed distance apart (`Style.figure_pitch`), so a large text has no room."""
    built, style = build(CUSTOM), STYLES["us"]
    large = replace(style, types=replace(style.types, number=Type(30), pin=Type(30)))
    crowds = [
        [f.problem for f in package(built, each).findings if " in the figure of K1, " in f.problem]
        for each in (style, large)
    ]
    assert crowds[0] == []
    assert 'on page 2, in the figure of K1, "OUT1" stands on "OUT2"' in crowds[1]


@pytest.mark.parametrize("name", STYLES)
def test_a_group_of_terminals_prints_its_strip_once_where_the_style_splits_the_two(
    name: str,
) -> None:
    """The strip stands at the first line, and the lines keep the gap of the style.

    A terminal of another strip prints its own, and so does the one after it.
    """
    style = STYLES[name]
    splits = style.labels.terminals == "split"
    for group, split, joined in (
        ("TB[7, 8, 9]", "TB 7 8 9", "TB-7 TB-8 TB-9"),
        ("(TB[7], TC[8], TB[9])", "TB 7 TC 8 TB 9", "TB-7 TC-8 TB-9"),
    ):
        built = build(GROUP.format(group=group))
        (page,) = package(built, style).pages
        put = page.placed
        said = [
            text.text
            for each in put.puts
            if isinstance(at := put.entries[each.entry].at, AtSlot)
            and at.name in ("strip", "screw")
            for text in each.texts
        ]
        assert said == (split if splits else joined).split()
        if "TC" not in split:
            assert spacing(put, "MTR1") == [style.line_gap] * 2


GROUP = """
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    TB = Strip("TB", T=Terminals(9))
    TC = Strip("TC", T=Terminals(9))
with Location("Field"):
    MTR1 = Motor("MTR1")
with Sheet("One"):
    with power(L1, L2, L3):
        with wire(CB1):
            with wire({group}): load(MTR1)
"""


@pytest.mark.parametrize("part", ["the gaps", "the boxes", "the chevrons"])
def test_the_rules_find_a_placement_that_gives_no_room(
    part: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    style = STYLES["iec"]
    # Centered ZIPLink pin names fit even in an unexpanded box. Use
    # names that actually need the extra width to exercise that check.
    built = build({"the gaps": CABLES[LONG_SPARE], "the boxes": LONG_NAMES}.get(part, PLUGS))
    assert faults(built, package(built, style)) == []
    match part:
        case "the gaps":
            monkeypatch.setattr(_Placer, "_gaps", flat)
        case "the boxes":
            monkeypatch.setattr(_Placer, "_look", plain)
        case _:
            monkeypatch.setattr(labels, "_descent", lambda name, style: 0.0)
            forget()
    try:
        assert faults(built, package(built, style))
    finally:
        monkeypatch.undo()
        forget()


def forget() -> None:
    """Drop the symbols that were drawn with other rules for the labels."""
    symbols.symbol.cache_clear()
    symbols.spread.cache_clear()
