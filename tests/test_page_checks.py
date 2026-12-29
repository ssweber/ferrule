"""Check that each check of `page_checks.py` reports a fault patched into a clean package.

Each test patches one thing into the pages of Tumbler, or of a drawing
that a page cut splits, and asks the check to report it. So a check that
passes on every drawing is not a check of nothing.

Two faults have no test here. A jumper that touches the stub of a pin
that it does not join is read from the lines that the page draws, and no
patch of the package moves them. A figure that the page does not draw
needs a patch of the scene, and the checks draw the scene from the
package.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import page_checks
import probes
import pytest
from one_plc_sheet import tumbler_with_one_plc_sheet
from page_drawings import TWO_SHEETS
from test_build import build_text
from test_figures import fed_from_t1
from test_grid import SHAPES, TUMBLER
from test_ladder import DEFECT_HEAD
from test_shapes import SHAPES as COMPOSED
from test_shapes import _record, check_grid, drawing

import ferrule
from ferrule import xref
from ferrule.built import BuiltProject
from ferrule.figures import FigurePlace, JumperPlace, TextPlace, spot
from ferrule.grid.cells import CUT_KINDS
from ferrule.grid.layers import AtList, AtSlot, Entry
from ferrule.grid.page import Package, Page, package
from ferrule.grid.place import _Placer
from ferrule.grid.refs import PART_KINDS, end

# A row too long for the sheet, which the cut splits between two columns.
CROSSING = "a row too long for the sheet, seed 169"

# The drawing of `probes.SHOWN` whose rail lands on the second minus screw of a supply, with
# the supply drawn as a block. The rail's name, "PS1 - / 2", names the screw after the tag.
SCREW_RAIL = probes.SHOWN["screws, a return to the second minus screw of a supply"][0].replace(
    "class Supply(Device):\n", 'class Supply(Device):\n        drawn_as = "block"\n'
)
# The supply of `probes`, drawn as a block. It has the outputs + and -, and a plain pin -2.
SUPPLY = probes._SUPPLY.replace(
    "class Supply(Device):\n", 'class Supply(Device):\n    drawn_as = "block"\n'
)
# A block whose right rail starts at -2. Its name, "PS1 -2 / 2", gives a pin that is no output.
RAIL_ON_A_PLAIN_PIN = probes.panel(
    f"{SUPPLY}\n{probes._R1}\n{probes._R2}",
    'with power(P, N1): load(PS1)\nwith power(PS1.pos, ret=PS1["-2"]):\n    load(R1)\n    load(R2)',
)
# A block whose right rail starts at PS1.neg, while -2 and both returns are wired to the earth rail
# G. No wire lands on -, so the rail's name, "PS1 / G", gives no pin. The build reports the bond as
# `two-sources`, and the page draws either way.
RAIL_WITH_NO_PIN_LANDED = probes.panel(
    f'G = Rail.earth("G")\n{SUPPLY}.pin("-2", G)\n'
    + "\n".join(f"{relay}.pin(Return, G)" for relay in (probes._R1, probes._R2)),
    "with power(P, N1): load(PS1)\nwith power(PS1.pos, ret=PS1.neg):\n    load(R1)\n    load(R2)",
)


def rails(found: Package) -> list[str]:
    """Return the name of each rail that the pages of *found* draw."""
    return [g.text for page in found.pages for g in page.placed.grid.glyphs if g.kind == "rail"]


@pytest.fixture(scope="module")
def tumbler() -> tuple[BuiltProject, Package]:
    """Return Tumbler with the rows of PLC1 on one sheet, and its pages (`one_plc_sheet`)."""
    source = tumbler_with_one_plc_sheet()
    built = ferrule.build(ferrule.record(TUMBLER, source=source))
    return built, package(built)


def patched_page(found: Package, label: str, change: Callable[[Page], Page]) -> Package:
    """Return *found* with page *label* changed by *change*."""
    return replace(
        found, pages=tuple(change(page) if page.label == label else page for page in found.pages)
    )


def patched_entry(page: Page, pick: Callable[[Entry], bool], text: str) -> Page:
    """Return *page* with the text of the first entry that *pick* picks set to *text*.

    An empty *text* prints nothing.
    """
    entries = list(page.placed.entries)
    index = next(i for i, entry in enumerate(entries) if pick(entry))
    entries[index] = replace(entries[index], text=text)
    return replace(page, placed=replace(page.placed, entries=tuple(entries)))


def patched_figure(page: Page, device: str, change: Callable[[FigurePlace], FigurePlace]) -> Page:
    """Return *page* with the figure of *device* changed by *change*."""
    return replace(
        page, figures=tuple(change(f) if f.device == device else f for f in page.figures)
    )


def blanked(found: Package, label: str, glyph: int, figure: bool = False) -> Package:
    """Return *found* with each reference of glyph *glyph* on page *label* printing nothing.

    With *figure* False, the reference to the glyph's figure keeps its text.
    """

    def change(page: Page) -> Page:
        entries = tuple(
            replace(entry, text="")
            if entry.layer == "references"
            and isinstance(entry.at, AtSlot | AtList)
            and entry.at.glyph == glyph
            and (figure or entry.mark != "figure")
            else entry
            for entry in page.placed.entries
        )
        return replace(page, placed=replace(page.placed, entries=entries))

    return patched_page(found, label, change)


def added(found: Package, label: str, entry: Entry) -> Package:
    """Return *found* with *entry* added to the entries of page *label*."""

    def change(page: Page) -> Page:
        return replace(page, placed=replace(page.placed, entries=(*page.placed.entries, entry)))

    return patched_page(found, label, change)


def printing(page: Page, kinds: Callable[[int], bool]) -> list[int]:
    """Return each glyph of *page* that *kinds* picks and that prints a reference, but for a figure's."""
    return sorted(
        {
            entry.at.glyph
            for entry in page.placed.entries
            if entry.layer == "references"
            and isinstance(entry.at, AtSlot | AtList)
            and entry.text
            and entry.mark != "figure"
            and kinds(entry.at.glyph)
        }
    )


def references_of_kind(page: Page, kinds: frozenset[str] | set[str]) -> Callable[[Entry], bool]:
    """Return a test for an entry of the references of a glyph of one of *kinds* that prints a text."""
    glyphs = page.placed.grid.glyphs

    def pick(entry: Entry) -> bool:
        return (
            entry.layer == "references"
            and isinstance(entry.at, AtSlot | AtList)
            and bool(entry.text)
            and glyphs[entry.at.glyph].kind in kinds
        )

    return pick


def test_each_check_passes_on_tumbler(tumbler: tuple[BuiltProject, Package]) -> None:
    built, found = tumbler
    assert page_checks.unnamed_references(built, found) == []
    assert page_checks.figure_faults(built, found) == []
    assert page_checks.cut_faults(found) == []
    assert page_checks.earth_faults(built, found) == []


def test_each_part_of_tumbler_with_its_references_blanked_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler
    count = 0
    for page in found.pages:
        glyphs = page.placed.grid.glyphs
        for index in printing(page, lambda i, glyphs=glyphs: glyphs[i].kind in PART_KINDS):
            glyph = glyphs[index]
            faults = page_checks.unnamed_references(built, blanked(found, page.label, index))
            assert any(
                f"{glyph.device}.{glyph.part} on page {page.label} prints no reference" in fault
                for fault in faults
            ), (page.label, glyph.text)
            count += 1
    assert count > 20


def blanked_arrows(built: BuiltProject, found: Package) -> int:
    """Check that each arrow of *found* with its reference blanked is reported, and return how many there are."""
    count = 0
    for page in found.pages:
        grid = page.placed.grid
        for index in printing(page, lambda i, grid=grid: end(grid, i) is not None):
            faults = page_checks.unnamed_references(built, blanked(found, page.label, index))
            assert any("prints 0 references" in fault for fault in faults), page.label
            count += 1
    return count


def test_each_arrow_of_tumbler_with_its_reference_blanked_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    # Two names go on to another sheet.
    assert blanked_arrows(*tumbler) == 2 * 2


def test_each_arrow_at_the_secondary_of_t1_with_its_reference_blanked_is_reported() -> None:
    built = fed_from_t1()
    # The secondary of T1 has two arrows here, and sheet 6 has a rail for each.
    assert blanked_arrows(built, package(built)) == 2 * 2 + 2 + 2


def test_an_arrow_whose_reference_names_another_place_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler

    def change(page: Page) -> Page:
        grid = page.placed.grid
        (index, *_) = printing(page, lambda i: end(grid, i) is not None)
        return patched_entry(
            page,
            lambda e: e.layer == "references" and isinstance(e.at, AtSlot) and e.at.glyph == index,
            "(8-99)",
        )

    faults = page_checks.unnamed_references(built, patched_page(found, "6", change))
    assert any("names no arrow" in fault for fault in faults)


def test_a_reference_of_a_coil_that_names_another_line_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler

    def change(page: Page) -> Page:
        pick = references_of_kind(page, PART_KINDS)
        return patched_entry(page, lambda e: pick(e) and e.contact is not None, "(8-99)")

    assert page_checks.unnamed_references(built, patched_page(found, "4", change))


def test_a_terminal_whose_zone_names_another_row_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler

    def wrong(figure: FigurePlace) -> FigurePlace:
        terminals = list(figure.terminals)
        i = next(i for i, t in enumerate(terminals) if t.zone is not None)
        zone = terminals[i].zone
        assert zone is not None
        terminals[i] = replace(terminals[i], zone=replace(zone, text="(4-99)"))
        return replace(figure, terminals=tuple(terminals))

    patched = patched_page(found, "4", lambda page: patched_figure(page, "PLC1", wrong))
    assert any("reads (4-99)" in fault for fault in page_checks.figure_faults(built, patched))


def test_a_terminal_whose_pin_a_row_draws_with_no_zone_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler

    def wrong(figure: FigurePlace) -> FigurePlace:
        terminals = list(figure.terminals)
        i = next(i for i, t in enumerate(terminals) if t.zone is not None)
        terminals[i] = replace(terminals[i], zone=None)
        return replace(figure, terminals=tuple(terminals))

    patched = patched_page(found, "4", lambda page: patched_figure(page, "PLC1", wrong))
    assert any("prints no zone" in fault for fault in page_checks.figure_faults(built, patched))


def test_a_terminal_whose_pin_no_row_draws_with_a_zone_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler

    def wrong(figure: FigurePlace) -> FigurePlace:
        terminals = list(figure.terminals)
        i = next(i for i, t in enumerate(terminals) if t.zone is None)
        zone = TextPlace("(not drawn)", "xref", terminals[i].x, terminals[i].y)
        terminals[i] = replace(terminals[i], zone=zone)
        return replace(figure, terminals=tuple(terminals))

    patched = patched_page(found, "4", lambda page: patched_figure(page, "PLC1", wrong))
    faults = page_checks.figure_faults(built, patched)
    assert any("reads (not drawn), and no row draws it" in fault for fault in faults)


def test_a_figure_off_the_grid_of_the_rows_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler

    def moved(figure: FigurePlace) -> FigurePlace:
        return replace(figure, box=replace(figure.box, x=figure.box.x + 1))

    patched = patched_page(found, "4", lambda page: patched_figure(page, "R5-8", moved))
    assert any("off the grid" in fault for fault in page_checks.figure_faults(built, patched))


def test_a_jumper_on_another_point_is_reported(tumbler: tuple[BuiltProject, Package]) -> None:
    built, found = tumbler

    def moved(figure: FigurePlace) -> FigurePlace:
        jumper: JumperPlace = figure.jumpers[0]
        return replace(figure, jumpers=(replace(jumper, point="PWS1:+"), *figure.jumpers[1:]))

    patched = patched_page(found, "4", lambda page: patched_figure(page, "R5-8", moved))
    assert any("has a dot on" in fault for fault in page_checks.figure_faults(built, patched))


def test_a_jumper_with_a_dot_off_the_stubs_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler

    def moved(figure: FigurePlace) -> FigurePlace:
        jumper = figure.jumpers[0]
        (x, y), *rest = jumper.dots
        return replace(
            figure, jumpers=(replace(jumper, dots=((x + 50, y), *rest)), *figure.jumpers[1:])
        )

    patched = patched_page(found, "4", lambda page: patched_figure(page, "R5-8", moved))
    assert any("dots on" in fault for fault in page_checks.figure_faults(built, patched))


def test_a_jumper_that_no_fitted_link_makes_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler
    links = tuple(replace(link, fitted=False) for link in built.links)
    faults = page_checks.figure_faults(replace(built, links=links), found)
    assert any("and no fitted link does" in fault for fault in faults)


def test_a_box_of_a_block_with_its_reference_blanked_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler
    glyphs = found.page("4").placed.grid.glyphs
    (index, *_) = (
        i for i, glyph in enumerate(glyphs) if glyph.kind in PART_KINDS and glyph.device == "PLC1"
    )
    faults = page_checks.figure_faults(built, blanked(found, "4", index, figure=True))
    assert any(f"{glyphs[index].text} on page 4 prints no reference" in f for f in faults)


def test_a_box_whose_reference_names_no_figure_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler

    def change(page: Page) -> Page:
        pick = references_of_kind(page, PART_KINDS)
        return patched_entry(page, lambda e: pick(e) and e.mark == "figure", "(4-99)")

    patched = patched_page(found, "4", change)
    assert any("reads (4-99), not (4-" in f for f in page_checks.figure_faults(built, patched))


@pytest.fixture(scope="module")
def two_sheets(tmp_path_factory: pytest.TempPathFactory) -> tuple[BuiltProject, Package]:
    """Return the drawing whose block has a figure on each of its two sheets, and its package."""
    built = build_text(tmp_path_factory.mktemp("two"), TWO_SHEETS, "panel.py")[1]
    return built, package(built)


def test_a_box_that_names_the_figure_on_another_page_is_reported(
    two_sheets: tuple[BuiltProject, Package],
) -> None:
    built, found = two_sheets
    assert page_checks.figure_faults(built, found) == []
    (entry,) = (e for e in found.page("3").placed.entries if e.mark == "figure")

    def change(page: Page) -> Page:
        return patched_entry(page, lambda e: e.mark == "figure", entry.text)

    faults = page_checks.figure_faults(built, patched_page(found, "2", change))
    assert any(f"reads {entry.text}, not (2-" in f for f in faults)


def test_a_box_at_a_wrong_place_or_in_part_is_reported(
    two_sheets: tuple[BuiltProject, Package],
) -> None:
    built, found = two_sheets
    assert page_checks.box_faults(built, found) == []
    (place,) = found.page("2").figures

    def faults(*boxes: FigurePlace, of: BuiltProject = built) -> list[str]:
        changed = patched_page(found, "2", lambda page: replace(page, figures=boxes))
        return page_checks.box_faults(of, changed)

    assert faults() == ["sheet 2 draws the boxes [], not ['K1']"]
    part = replace(place, terminals=place.terminals[1:])
    assert "the box of K1 on page 2 does not have each terminal once" in faults(part)
    turned = [replace(t, y=-t.y) for t in place.terminals]
    (order,) = faults(replace(place, terminals=tuple(turned)))
    assert order == "the west side of the box of K1 on page 2 is not in the order of the module"
    inside = replace(place, ink=replace(place.ink, x=0.0))
    assert faults(inside) == ["the box of K1 on page 2 stands in the rows"]
    # With K1 in no show=, its box must be on a sheet of its own.
    bare = replace(built, sheets=[replace(sheet, show=()) for sheet in built.sheets])
    assert faults(place, of=bare)[0] == "the pages are of the sheets [2, 3], not [2, 3, 4]"


@pytest.mark.parametrize("text", ["(2-99)", ""], ids=["another", "none"])
def test_a_rail_of_a_supply_output_that_names_another_place_or_none_is_reported(
    tumbler: tuple[BuiltProject, Package], text: str
) -> None:
    built, found = tumbler

    def change(page: Page) -> Page:
        return patched_entry(page, references_of_kind(page, {"rail"}), text)

    patched = patched_page(found, "3", change)
    assert any("PWS1 / 24vdc" in f for f in page_checks.line_end_faults(built, patched))


@pytest.fixture(scope="module")
def two_supplies(tmp_path_factory: pytest.TempPathFactory) -> tuple[BuiltProject, Package]:
    """Return Tumbler with a second figure of PWS1 on sheet 6, and its package."""
    text = tumbler_with_one_plc_sheet()
    shown = text.replace('Sheet("Control", show=[R5_8])', 'Sheet("Control", show=[R5_8, PWS1])')
    assert shown != text
    built = build_text(tmp_path_factory.mktemp("supplies"), shown, "panel.py")[1]
    return built, package(built)


@pytest.mark.parametrize("pick", ["second", "both"])
def test_a_rail_whose_reference_names_another_figure_is_reported(
    two_supplies: tuple[BuiltProject, Package], pick: str
) -> None:
    built, found = two_supplies
    assert page_checks.figure_faults(built, found) == []
    pick_rail = references_of_kind(found.page("3"), {"rail"})
    (entry, *_) = (e for e in found.page("3").placed.entries if pick_rail(e))
    assert page_checks.cites(entry.text) == [entry.text] and entry.text.startswith("(2-")
    # Sheet 6 draws the same terminal on a figure of its own.
    (first,) = (figure for figure in found.page("2").figures if figure.device == "PWS1")
    (second,) = (figure for figure in found.page("6").figures if figure.device == "PWS1")
    (pin, *_) = (t.pin for t in first.terminals if xref.cite(spot("2", t)) == entry.text)
    (other, *_) = (xref.cite(spot("6", t)) for t in second.terminals if t.pin == pin)
    text = {"second": other, "both": f"{entry.text} {other}"}[pick]

    def change(page: Page) -> Page:
        return patched_entry(page, references_of_kind(page, {"rail"}), text)

    faults = page_checks.line_end_faults(built, patched_page(found, "3", change))
    assert any(f"reads {other}, which it does not stand for" in fault for fault in faults), faults


def test_a_rail_that_stands_for_no_supply_output_and_prints_a_reference_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler
    # The line L1 comes from outside the panel.
    glyphs = found.page("2").placed.grid.glyphs
    (index, *_) = (i for i, glyph in enumerate(glyphs) if glyph.text == "L1")
    patched = added(found, "2", Entry("references", AtSlot(index, "refs"), "(2-05)"))
    faults = page_checks.line_end_faults(built, patched)
    assert faults == ["extra: L1 on page 2 reads (2-05), which it does not stand for"]


def test_an_address_that_a_card_leaves_out_or_prints_on_another_line_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler
    assert page_checks.address_faults(built, found) == []

    def change(page: Page) -> Page:
        # The place of X001 gets the text of X002, and the place of X002 that of X001.
        put = page.placed
        other = {"X001": "X002", "X002": "X001"}
        puts = tuple(
            replace(
                each, texts=tuple(replace(t, text=other.get(t.text, t.text)) for t in each.texts)
            )
            for each in put.puts
        )
        return replace(page, placed=replace(put, puts=puts))

    faults = page_checks.address_faults(built, patched_page(found, "4", change))
    assert faults == [
        "X001 of PLC1 on page 4 is on 0 of the lines of its pins, not on one",
        "X002 of PLC1 on page 4 is on 0 of the lines of its pins, not on one",
        "X002 of PLC1 on page 4 is not on the line of its pin",
        "X001 of PLC1 on page 4 is not on the line of its pin",
    ]


def test_a_rail_on_a_screw_of_a_supply_output_names_the_output() -> None:
    check_grid(SCREW_RAIL)
    built = ferrule.build(_record(SCREW_RAIL))
    found = package(built)
    assert page_checks.package_faults(built, found) == []
    page = found.pages[0]
    glyphs = page.placed.grid.glyphs
    (index,) = (i for i, glyph in enumerate(glyphs) if glyph.text == "PS1 - / 2")

    def change(page: Page) -> Page:
        return patched_entry(
            page,
            lambda e: e.layer == "references" and isinstance(e.at, AtSlot) and e.at.glyph == index,
            "(2-99)",
        )

    patched = patched_page(found, page.label, change)
    assert any("PS1 - / 2" in fault for fault in page_checks.line_end_faults(built, patched))


def test_a_rail_named_after_a_plain_pin_of_a_supply_names_the_pin() -> None:
    check_grid(RAIL_ON_A_PLAIN_PIN)
    built = ferrule.build(_record(RAIL_ON_A_PLAIN_PIN))
    found = package(built)
    assert page_checks.package_faults(built, found) == []
    (rail,) = (end for end in page_checks.line_ends(found.pages[0]) if end.text == "PS1 -2 / 2")
    (figure,) = found.pages[-1].figures
    (terminal,) = (each for each in figure.terminals if each.pin == "-2")
    assert rail.words == (xref.cite(spot(found.pages[-1].label, terminal)),)


def test_a_rail_whose_own_pin_takes_no_wire_prints_the_zone_of_its_output() -> None:
    built = ferrule.build(_record(RAIL_WITH_NO_PIN_LANDED))
    assert [f.code for f in built.findings] == ["two-sources"]
    found = package(built)
    assert "PS1 / G" in rails(found)
    assert page_checks.package_faults(built, found) == []


OTHER_SHEET = probes.panel(
    f'{probes._R1}\n{probes._R2}\nLS1 = LimitSwitch("LS1")',
    "with power(P, ret=N1), wire(LS1.no):\n    load(R1)\n"
    'with Sheet("T"):\n    with power(LS1["14"], ret=N1): load(R2)',
)


@pytest.mark.parametrize(
    ("label", "kind", "said"),
    [
        ("3", "source", "sheet: LS1 on page 3 reads nothing, and names no arrow"),
        ("2", "arrow", "back: the arrow 1 on page 2 does not refer back to (3-08)"),
    ],
)
def test_a_name_of_a_pin_of_another_sheet_without_a_reference_is_reported(
    label: str, kind: str, said: str
) -> None:
    built = ferrule.build(_record(OTHER_SHEET))
    found = package(built)
    assert page_checks.package_faults(built, found) == []

    def change(page: Page) -> Page:
        return patched_entry(page, references_of_kind(page, {kind}), "")

    faults = page_checks.line_end_faults(built, patched_page(found, label, change))
    assert faults[0].startswith(said), faults


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("(3-07) (3-40)", "reads (3-40), and no text there names it"),
        ("", "prints no reference"),
    ],
    ids=["two", "none"],
)
def test_an_arrow_to_a_box_with_another_reference_or_none_is_reported(text: str, said: str) -> None:
    lamp = 'LT1 = PilotLight("LT1").pin("X1", LS1["14"]).pin("X2", N1)'
    rows = f'LS1 = LimitSwitch("LS1")\n{probes._R1}\n{lamp}'
    built = ferrule.build(
        _record(probes.panel(rows, "with power(P, ret=N1), wire(LS1.no): load(R1)"))
    )
    found = package(built)
    assert page_checks.package_faults(built, found) == []

    def change(page: Page) -> Page:
        return patched_entry(page, references_of_kind(page, {"arrow"}), text)

    faults = page_checks.line_end_faults(built, patched_page(found, "2", change))
    assert any(f"the arrow LT1-X1 on page 2 {said}" in fault for fault in faults), faults


def test_a_terminal_without_a_zone_that_a_name_stands_for_is_reported() -> None:
    built = ferrule.build(_record(SCREW_RAIL))
    found = package(built)

    def change(page: Page) -> Page:
        def bare(place: FigurePlace) -> FigurePlace:
            return replace(place, terminals=tuple(replace(t, zone=None) for t in place.terminals))

        return patched_figure(page, "PS1", bare)

    faults = page_checks.line_end_faults(built, patched_page(found, found.pages[-1].label, change))
    assert any("PS1:- prints no zone, and" in fault for fault in faults), faults


def test_an_arrow_of_a_cut_that_names_another_place_is_reported() -> None:
    built = ferrule.build(_record(SHAPES[CROSSING]))
    found = package(built)
    assert page_checks.cut_faults(found) == []
    label = next(
        page.label
        for page in found.pages
        if any(references_of_kind(page, CUT_KINDS)(entry) for entry in page.placed.entries)
    )

    def change(page: Page) -> Page:
        return patched_entry(page, references_of_kind(page, CUT_KINDS), "(1-99)")

    assert page_checks.cut_faults(patched_page(found, label, change))


def test_each_arrow_of_a_cut_with_its_reference_blanked_or_doubled_is_reported() -> None:
    found = package(ferrule.build(_record(SHAPES[CROSSING])))
    count = 0
    for page in found.pages:
        glyphs = page.placed.grid.glyphs
        for index in printing(page, lambda i, glyphs=glyphs: glyphs[i].kind in CUT_KINDS):
            faults = page_checks.cut_faults(blanked(found, page.label, index))
            assert any("prints 0 references" in fault for fault in faults), page.label
            twice = added(found, page.label, Entry("references", AtSlot(index, "refs"), "(1-01)"))
            assert any("prints 2 references" in fault for fault in page_checks.cut_faults(twice))
            count += 1
    assert count >= 2


def test_an_earth_mark_with_no_name_in_a_project_of_two_earth_rails_is_reported(
    tmp_path: Path,
) -> None:
    head = DEFECT_HEAD.replace(
        'Motor("MTR2").pin(Earth, PE)', 'Motor("MTR2").pin(Earth, Rail.earth("PE2"))'
    )
    rows = "    with power(L1, L2, L3):\n        load(MTR1)\n        load(MTR2)\n"
    built = build_text(tmp_path, head + rows, "panel.py")[1]
    found = package(built)
    assert page_checks.earth_faults(built, found) == []

    def change(page: Page) -> Page:
        return patched_entry(
            page,
            lambda e: e.layer == "stubs" and isinstance(e.at, AtSlot) and e.at.name == "rail",
            "",
        )

    patched = patched_page(found, found.pages[0].label, change)
    assert page_checks.earth_faults(built, patched)


def test_an_earth_mark_with_a_name_in_a_project_of_one_earth_rail_is_reported(
    tumbler: tuple[BuiltProject, Package],
) -> None:
    built, found = tumbler
    (stub, *_) = (stub for stub in found.page("2").placed.grid.stubs if stub.name == "earth")
    patched = added(found, "2", Entry("stubs", AtSlot(stub.glyph, "rail"), "PE"))
    assert page_checks.earth_faults(built, patched)


def test_a_chevron_on_a_text_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    # A pin of a sensor on an extension in a receptacle draws two chevrons.
    # Six at each pin reach the name of the Return stub's rail under the sensor, when the stub
    # does not grow with them.
    text = drawing(COMPOSED["prox on an extension in a receptacle"])
    built = ferrule.build(_record(text))
    assert page_checks.chevron_faults(package(built)) == []
    devices = tuple(replace(d, plugs=dict.fromkeys(d.plugs, 6)) for d in built.devices)
    monkeypatch.setattr(_Placer, "_look", lambda placer, index: placer.st)
    faults = page_checks.chevron_faults(package(replace(built, devices=devices)))
    assert any("stands on 'N1'" in fault for fault in faults), faults
