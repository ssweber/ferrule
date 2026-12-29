"""Where the pages draw the pins of a card that no row uses, and the spare cores of a cable.

A leftover pin of a card on a terminal module goes on the sheet with the nearest used pin. The spare
cores of a cable that a `show=` lists stand only on the drawing of the cable (`docs/decisions.md`,
"Drawings"). The drawings are `LEFTOVERS` and `SPARED` in `tests/grid_shapes.py`. Each says which
sheet has what.
"""

from __future__ import annotations

import random
from dataclasses import replace

import pytest
from grid_shapes import LEFTOVERS, SPARED, leftover
from once import free_sheets
from test_shapes import _record, check_grid
from ways import STYLES

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.cells import Grid
from ferrule.grid.compose import grid
from ferrule.grid.mismatch import mismatches
from ferrule.grid.nets import check, check_pages
from ferrule.grid.page import package
from ferrule.ids import PinId
from ferrule.scene import Text
from ferrule.style import PRESETS

PLACES = "C1 X1 X2 X3 X4 C2 X5 X6 X7 X8 - V1 Y1 Y2 Y3 Y4 V2 Y5 Y6 C0".split()
"""The pins of a C0-10DD2E-D by their places on its connector. Place 11 is empty."""


def built_of(text: str) -> BuiltProject:
    built = ferrule.build(_record(text))
    assert [f.concise() for f in built.errors] == []
    return built


def place_of(core: str) -> str:
    """Return the pin of the card at the core "P1-3" of its cable, or "-" at the empty place."""
    return PLACES[int(core.removeprefix("P1-")) - 1]


def cores(found: Grid) -> list[str]:
    """Return the pin of the card at each core of a ZIPLink cable on *found*, in the order of the tracks."""
    return [
        place_of(cell.w.pin.pin)
        for _, cell in sorted(found.cells.items())
        if cell.glyph is not None and found.glyphs[cell.glyph].cable is not None
        if cell.w is not None and isinstance(cell.w.pin, PinId)
    ]


def stated(built: BuiltProject) -> dict[int, str]:
    """Return the leftover pins that the build puts on each sheet."""
    return {
        each.sheet: " ".join(place_of(pin.core.pin) for pin in each.pins)
        for each in built.free_pins
    }


@pytest.mark.parametrize("name", LEFTOVERS)
def test_a_leftover_pin_is_on_the_sheet_with_the_nearest_used_pin(name: str) -> None:
    text, wanted = LEFTOVERS[name]
    built = built_of(text)
    assert stated(built) == wanted
    free = set(" ".join(wanted.values()).split())
    drawn = {sheet.number: cores(grid(built, sheet)) for sheet in built.sheets}
    for number, pins in drawn.items():
        assert " ".join(pin for pin in pins if pin in free) == wanted.get(number, "")
    assert {pin for pins in drawn.values() for pin in pins} == set(PLACES)


@pytest.mark.parametrize("preset", STYLES)
@pytest.mark.parametrize("name", LEFTOVERS)
def test_the_pages_of_leftover_pins_check_clean(name: str, preset: str) -> None:
    check_grid(LEFTOVERS[name][0], STYLES[preset])


def test_the_order_of_the_file_does_not_move_a_leftover_pin() -> None:
    """The numbers of the sheets are stated, and their order in the file changes."""
    sheets = ("X1 X4", "X3 X5 Y1", "X1 Y6")
    want = stated(built_of(leftover(*sheets, numbers=(5, 3, 8))))
    assert want == stated(built_of(leftover(*sheets[::-1], numbers=(8, 3, 5))))
    rows = [" ".join(points.split()[::-1]) for points in sheets]
    assert want == stated(built_of(leftover(*rows, numbers=(5, 3, 8))))
    # X1 is on sheets 5 and 8, so C1 goes to sheet 5.
    assert "C1" in want[5].split()


def test_the_build_and_a_search_from_each_pin_agree() -> None:
    """The points of each drawing go to one, two or three sheets, or to none, by a fixed seed."""
    rng = random.Random(1)
    points = [pin for pin in PLACES if pin[0] in "XY"]
    for _ in range(60):
        used = rng.sample(points, rng.randint(1, len(points)))
        sheets = [[] for _ in range(rng.randint(1, 3))]
        for point in used:
            # Rows of several sheets can read one input. An output can be in one row only.
            times = rng.choice((1, 1, 1, len(sheets))) if point[0] == "X" else 1
            for sheet in rng.sample(sheets, times):
                sheet.append(point)
        built = built_of(leftover(*(" ".join(each) for each in sheets if each)))
        assert {pin.core: each.sheet for each in built.free_pins for pin in each.pins} == (
            free_sheets(built)
        )


def test_a_module_whose_terminals_alone_are_named_draws_no_leftover_pin() -> None:
    """No row draws the cable, so no sheet does. The first sheet here names a terminal of the module."""
    text = leftover("X1", "X2").replace("sense(PLC1.x[1])", "feed(ZL1.X1)")
    built = ferrule.build(_record(text))
    assert {each.sheet for each in built.free_pins} == {3}
    assert set(cores(grid(built, built.sheets[1]))) == set(PLACES)


def drawings(built: BuiltProject, preset: str, draw_spares: bool = True) -> tuple[list, list]:
    """Return the spare cores on the rows, as (sheet, core), and the word at each spare of a drawing of a cable."""
    found = package(built, replace(STYLES[preset], draw_spares=draw_spares))
    assert [f.concise() for f in found.findings] == []
    rows = [
        (page.number, core)
        for page in found.pages
        for glyph in page.placed.grid.glyphs
        for core in glyph.spares
    ]
    shown = [
        (page.number, item.text)
        for page in found.pages
        for group in page.tables
        for item in group.items
        if isinstance(item, Text) and item.text.startswith("spare")
    ]
    return rows, shown


@pytest.mark.parametrize("draw_spares", [True, False], ids=["spares on", "spares off"])
@pytest.mark.parametrize("preset", STYLES)
@pytest.mark.parametrize("name", SPARED)
def test_a_spare_core_is_on_one_sheet(name: str, preset: str, draw_spares: bool) -> None:
    text, sheet, shown, spares = SPARED[name]
    built = built_of(text)
    (each,) = built.spare_cores
    assert (each.tag, each.sheet, each.shown, each.cores) == (
        "W1",
        sheet,
        shown,
        tuple(spares.split()),
    )
    rows, cable = drawings(built, preset, draw_spares)
    if shown:
        # The drawing of the cable has every core, with the note of a core that has one.
        noted = [(sheet, f"spare, {note.text}") for note in built.notes]
        assert (rows, cable) == ([], [(sheet, "spare")] * len(each.cores) + noted)
    else:
        assert cable == []
        assert rows == ([(sheet, core) for core in each.cores] if draw_spares else [])
    if draw_spares:
        check_grid(text, STYLES[preset])


@pytest.mark.parametrize("name", [name for name in SPARED if "note" in name])
def test_the_rows_print_a_note_also_when_a_show_lists_the_cable(name: str) -> None:
    found = package(built_of(SPARED[name][0]))
    notes = [(p.number, n) for p in found.pages for g in p.placed.grid.glyphs for n in g.notes]
    assert notes == [(2, "6 cut")]


def said(pages: list[Grid], built: BuiltProject, index: int = 0) -> list[tuple[str, str]]:
    return [(f.kind, f.text) for f in check_pages(pages, built, built.sheets[index])]


def test_the_check_reports_a_leftover_pin_on_the_wrong_sheet_or_on_two_places() -> None:
    built = built_of(LEFTOVERS["the inputs and the outputs on two sheets"][0])
    first, second = built.sheets
    inputs, outputs = built.free_pins
    # A sheet that draws every leftover pin, as if the outputs were on it too.
    every = replace(built, free_pins=[replace(inputs, pins=inputs.pins + outputs.pins)])
    text = "the free pin ZL1:P1-20 of ZL1's ZL_C0_CBL20"
    assert ("unplaced", text) in said([grid(every, first)], built)
    assert ("undrawn", text) in said([grid(every, second)], built, 1)
    here = grid(built, second)
    assert said([here], built, 1) == []
    twice = said([here, replace(here, label="3.1")], built, 1)
    assert ("twice", text) in twice
    # Two rows can draw Y1, so its core is no fault of this kind.
    assert ("twice", text.replace("P1-20", "P1-13")) not in twice


def test_the_check_reports_a_spare_core_that_is_missing_or_drawn_again() -> None:
    alone, listed = (
        built_of(SPARED[f"a cable that {how}"][0])
        for how in ("no show= lists", "a later sheet lists")
    )
    with_spares, without = grid(alone, alone.sheets[0]), grid(listed, listed.sheets[0])
    five, six = (f"the spare core {core} of W1" for core in "56")
    assert said([with_spares], alone) == said([without], listed) == []
    assert said([without], alone) == [("undrawn", five), ("undrawn", six)]
    assert said([with_spares], listed) == [("unplaced", five), ("unplaced", six)]
    glyphs = tuple(
        replace(glyph, spares=("5", "5")) if glyph.spares else glyph for glyph in with_spares.glyphs
    )
    again = replace(with_spares, glyphs=glyphs)
    assert said([again], alone) == [("undrawn", six), ("twice", five)]
    # With `draw_spares = false`, the page must have none.
    sheet = alone.sheets[0]
    assert check(without, alone, sheet, draw_spares=False) == []
    assert {f.kind for f in check(with_spares, alone, sheet, draw_spares=False)} == {"unplaced"}


def test_the_warning_names_the_spare_core_and_the_leftover_pin() -> None:
    alone = built_of(SPARED["a cable that no show= lists"][0])
    found = grid(alone, alone.sheets[0])
    glyphs = tuple(
        replace(glyph, spares=("5", "5")) if glyph.spares else glyph for glyph in found.glyphs
    )
    (warning,) = mismatches(alone, alone.sheets[0], [replace(found, glyphs=glyphs)])
    assert warning.code == "page-mismatch"
    assert "the spare core 6 of W1 is not drawn" in warning.problem
    assert "the spare core 5 of W1 is drawn more than once" in warning.problem
    built = built_of(LEFTOVERS["the inputs and the outputs on two sheets"][0])
    inputs, outputs = built.free_pins
    every = replace(built, free_pins=[replace(inputs, pins=inputs.pins + outputs.pins)])
    (warning,) = mismatches(built, built.sheets[0], [grid(every, built.sheets[0])])
    assert "the free pin ZL1:P1-11 of ZL1's ZL_C0_CBL20 is drawn on the wrong sheet" in (
        warning.problem
    )


def test_no_preset_hides_the_spare_cores() -> None:
    assert all(style.draw_spares for style in PRESETS.values())
