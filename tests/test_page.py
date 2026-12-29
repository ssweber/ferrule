"""Check the whole pages that the grid draws (`ferrule.grid.page`, `ferrule.grid.refs`, `ferrule.frame`).

`package()` gives each page its rows, its figures, its cross-references
and the lines that its border numbers. The tests check what each
reference of Tumbler names, and not its text: they find the part, the
terminal or the arrow that stands at the place that the text names.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

import page_drawings as pages
import pytest
import test_shapes as shapes
from page_checks import cites, drawn_keys, line_ends, part_keys, references_of
from test_build import build_text
from test_cut import DRAWINGS, sweep
from test_grid import PUMP, SHAPES, TUMBLER, ladders
from test_place import WAYS, permuted, picture
from ways import directed, reading, sized

import ferrule
import ferrule.grid.page
from ferrule import figures, fonts, frame, symbols, xref
from ferrule.built import BuiltProject, BuiltSheet
from ferrule.flow import LEVEL, UPRIGHT, Flow
from ferrule.grid.cells import CUT_KINDS, NAME_KINDS, Grid, cells_of, parts_of
from ferrule.grid.compose import _Composer
from ferrule.grid.layers import AtComment, AtSlot, Entry
from ferrule.grid.overlaps import overlaps
from ferrule.grid.page import Package, draw, package
from ferrule.grid.place import _Placer, place, reworded
from ferrule.grid.placed import Placed
from ferrule.grid.sheet import composed, placed
from ferrule.ids import NodeId
from ferrule.ladder import ladder_sheet
from ferrule.scene import Group, Item, Text
from ferrule.style import PRESETS, STYLE, Border, LabelStyle, Style, SymbolSet
from ferrule.svg import svg


@pytest.fixture(scope="module")
def tumbler() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER))


@pytest.fixture(scope="module")
def pump() -> BuiltProject:
    return ferrule.build(ferrule.record(PUMP))


@pytest.fixture(scope="module")
def tumbler_pages(tumbler: BuiltProject) -> Package:
    return package(tumbler)


# ── What a reference names ────────────────────────────────────────────


def test_each_reference_under_a_part_names_one_part_or_terminal(
    tumbler: BuiltProject, tumbler_pages: Package
) -> None:
    """Each line under a part of Tumbler names one part or one terminal.

    The place of its text holds one of the parts that it can name: a part
    of the same device, or a terminal of the part's figure.
    """
    mine, _ = references_of(tumbler, tumbler_pages)
    assert mine
    for key, found in mine.items():
        for lines in found:
            for _, names in lines:
                assert len(names) == 1, (key, names)


def test_the_text_after_an_arrow_names_an_arrow_of_the_other_side(
    tumbler: BuiltProject, tumbler_pages: Package
) -> None:
    _, mine = references_of(tumbler, tumbler_pages)
    assert mine
    for found in mine.values():
        for names in found:
            assert names


def test_each_box_of_a_block_device_names_its_figure(
    tumbler: BuiltProject, tumbler_pages: Package
) -> None:
    """Each screw cell of a block device has a figure on its page.

    A box whose reference names its figure lists each page whose rows draw
    one of its parts, once each and in the order of the pages.
    """
    blocks = {device.tag for device in tumbler.devices if device.drawn_as == "block"}
    devices = figures.blocks(tumbler)
    order = [page.label for page in tumbler_pages.pages]
    home: dict[tuple[str, str], set[str]] = {}
    for page in tumbler_pages.pages:
        for figure in page.figures:
            for terminal in figure.terminals:
                home.setdefault((figure.device, terminal.pin), set()).add(page.label)
    by_rows = drawn_keys(tumbler_pages, devices)
    count = 0
    for page in tumbler_pages.pages:
        grid = page.placed.grid
        refs = {
            entry.at.glyph: entry
            for entry in page.placed.entries
            if entry.layer == "references"
            and isinstance(entry.at, AtSlot)
            and entry.mark == "figure"
        }
        for index, glyph in enumerate(grid.glyphs):
            if glyph.device not in blocks or glyph.kind in NAME_KINDS:
                continue
            count += len(parts_of(glyph))
            parts = part_keys(grid, glyph, devices)
            for keys in parts:
                homes = [home.get(key, set()) for key in keys]
                assert all(page.label in pages for pages in homes), glyph.text
            assert parts, f"{glyph.text} of page {page.label} has no figure there"
            entry = refs.get(index)
            if entry is not None:
                cited = [word.strip("()").split("-")[0] for word in cites(entry.text)]
                assert cited == [
                    label for label in order if any(keys <= by_rows[label] for keys in parts)
                ], entry.text
    assert count > 20


def test_a_zone_of_a_figure_names_the_first_row_of_its_pin(
    tumbler: BuiltProject, tumbler_pages: Package
) -> None:
    """A zone names the first row of its pin on the figure's own page, else the first in the package.

    No row draws + and - of PWS1. Their zones name the first text that stands for the pin.
    """
    devices = figures.blocks(tumbler)
    rows: dict[tuple[str, str], list[tuple[str, str]]] = {}
    texts: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for page in tumbler_pages.pages:
        put = page.placed
        for index, glyph in sorted(
            enumerate(put.grid.glyphs), key=lambda found: (found[1].track, found[1].column)
        ):
            if glyph.kind in NAME_KINDS:
                continue
            box = put.glyphs[index].box
            for track, column in cells_of(glyph):
                spot = xref.Spot(page.label, box.x + box.w / 2, put.middle(track, column)[1])
                for port in put.grid.cells[track, column].ports:
                    if port.pin is not None and (key := figures.block_pin(devices, port.pin)):
                        rows.setdefault(key, []).append((page.label, xref.cite(spot)))
        for end in line_ends(page):
            for pin in end.pins:
                key = (pin.tag, pin.pin)
                texts.setdefault(key, []).append((page.label, xref.cite(end.at)))
    zones = 0
    for page in tumbler_pages.pages:
        for figure in page.figures:
            for terminal in figure.terminals:
                if terminal.zone is None:
                    continue
                zones += 1
                key = (figure.device, terminal.pin)
                found = rows.get(key) or texts.get(key, [])
                own = [cited for label, cited in found if label == page.label]
                want = (own or [cited for _, cited in found] or [xref.NOT_DRAWN])[0]
                assert terminal.zone.text == want
    assert zones > 20


def test_the_border_numbers_each_line_that_a_reference_names(tumbler_pages: Package) -> None:
    named_lines: dict[str, set[int]] = {}
    texts = [
        entry.text
        for page in tumbler_pages.pages
        for entry in page.placed.entries
        if entry.layer == "references"
    ]
    texts += [
        terminal.zone.text
        for page in tumbler_pages.pages
        for figure in page.figures
        for terminal in figure.terminals
        if terminal.zone is not None
    ]
    for text in texts:
        for word in cites(text):
            if word in (xref.NOT_DRAWN, xref.SPARE) or not word.startswith("("):
                continue
            label, _, line = word.strip("()").rpartition("-")
            named_lines.setdefault(label, set()).add(int(line))
    assert named_lines
    for page in tumbler_pages.pages:
        assert named_lines.get(page.label, set()) <= page.lines, page.label


# ── Whole pages ───────────────────────────────────────────────────────


def groups(items: Iterable[Item], name: str) -> list[Group]:
    found: list[Group] = []
    for item in items:
        if isinstance(item, Group):
            if name in item.classes:
                found.append(item)
            found += groups(item.items, name)
    return found


# The figures of each page of Tumbler that draws one. Sheet 6 draws the contacts of R5-8, so it
# draws a figure of R5-8 too.
TUMBLER_FIGURES = {
    "2": ["PWS1"],
    "4": ["PLC1", "R5-8"],
    "5": ["AI2"],
    "6": ["R5-8"],
    "7": ["HMI1"],
}


# Sheet 3 has a row that feeds TB2, and its tables of TB1, TB2 and TB3 go on the page after it.
TUMBLER_PAGES = ["2", "3", "3.1", "4", "5", "6", "7", "8", "9"]


def test_every_sheet_of_tumbler_is_a_page_with_its_figures(
    tumbler: BuiltProject, tumbler_pages: Package
) -> None:
    assert {page.number for page in tumbler_pages.pages} == {s.number for s in tumbler.sheets}
    assert [page.label for page in tumbler_pages.pages] == TUMBLER_PAGES
    for page in tumbler_pages.pages:
        assert [f.device for f in page.figures] == TUMBLER_FIGURES.get(page.label, [])
        assert not page.placed.problems
    assert not tumbler_pages.findings


@pytest.mark.parametrize("flow", [LEVEL, UPRIGHT], ids=["level", "upright"])
def test_every_page_of_tumbler_and_the_pump_draws_whole(
    tumbler: BuiltProject, pump: BuiltProject, flow: Flow
) -> None:
    for built in (tumbler, pump):
        found = package(built, directed(STYLE, flow))
        assert [page.number for page in found.pages if not page.continued] == [
            sheet.number for sheet in built.sheets
        ]
        for page in found.pages:
            scene = draw(built, page)
            assert (scene.width, scene.height) == (STYLE.page_width, STYLE.page_height)
            (edge,) = groups(scene.items, "border")
            assert len(groups(scene.items, "figure")) == len(page.figures)
            assert "<svg" in svg(scene)
            # The rows stay inside the room for the rows, left of the figures.
            rows = frame.Frame(STYLE).rows
            taken = figures.width(page.figures, STYLE)
            put = page.placed
            if put.grid.glyphs:
                right = max(g.box.x + g.box.w for g in put.glyphs)
                bottom = max(g.box.y + g.box.h for g in put.glyphs)
                assert min(g.box.x for g in put.glyphs) >= rows.x - 1e-6
                assert min(g.box.y for g in put.glyphs) >= rows.y - 1e-6
                assert right <= rows.x + rows.w - taken + 1e-6
                assert bottom <= rows.y + rows.h + 1e-6
            assert edge.items


TEXTS = {
    "us": PRESETS["us"],
    "iec": PRESETS["iec"],
    "level texts": reading(STYLE, number=False, rail=False),
    "turned pins": reading(STYLE, pin=True),
    "turned pins right": reading(replace(STYLE, labels=LabelStyle(upright_pins="right")), pin=True),
    "turned pins split": reading(replace(STYLE, labels=LabelStyle(terminals="split")), pin=True),
    "pins right": replace(STYLE, labels=LabelStyle(upright_pins="right")),
    "split": replace(STYLE, labels=LabelStyle(terminals="split")),
    "no look": Style(),
}
"""Each preset, a style for each value of a text setting that the default does not have, and the style with no look."""


@pytest.mark.parametrize("name", TEXTS)
@pytest.mark.parametrize("flow", [LEVEL, UPRIGHT], ids=["level", "upright"])
def test_every_page_draws_with_each_preset_and_each_text_setting(
    tumbler: BuiltProject, pump: BuiltProject, flow: Flow, name: str
) -> None:
    """Each page draws, and the placement reports each text that stands on another thing."""
    style = directed(TEXTS[name], flow)
    turned = 0
    for built in (tumbler, pump):
        found = package(built, style)
        assert [page.number for page in found.pages if not page.continued] == [
            sheet.number for sheet in built.sheets
        ]
        for page in found.pages:
            put = page.placed
            assert overlaps(put) == []
            # Each crowded place is a warning of the package, which names the page.
            crowded = [f for f in found.findings if f.code == "page-crowded"]
            said = [f for f in crowded if f.problem.startswith(f"on page {page.label}, ")]
            assert len(said) == len(put.problems)
            assert {f.level for f in crowded} <= {"warning"}
            if flow == LEVEL:
                assert not put.problems
            numbers = [t for each in put.puts for t in each.texts if t.role == "number"]
            turns = flow == UPRIGHT and style.types.number.along
            assert {t.angle for t in numbers} <= ({-90} if turns else {0})
            drawn = svg(draw(built, page))
            assert drawn.count("rotate(-90") >= len(numbers) * turns
            turned += len(numbers) * turns
    assert (turned > 0) == (flow == UPRIGHT and style.types.number.along)


def test_the_border_of_a_page_is_the_border_of_the_frame(
    tumbler: BuiltProject, tumbler_pages: Package
) -> None:
    """The page draws its border with `frame.border()`.

    It numbers the lines from the top of the room for the rows
    (`Frame.span`), where the name of a rail can stand. The page that has
    only tables of strips numbers no line, and neither does the page that
    has only cables.
    """
    assert [page.label for page in tumbler_pages.pages if page.tables] == ["3.1", "9"]
    for page in tumbler_pages.pages:
        span = None if page.tables else frame.Frame(STYLE).span
        (mine,) = groups(draw(tumbler, page).items, "border")
        grid = page.placed.grid
        assert mine.items == tuple(
            frame.border(
                tumbler.project,
                frame.page_title(grid.title, page.continued),
                grid.label,
                False,
                page.lines,
                span,
                STYLE,
                tumbler.title_block,
            )
        )


@pytest.mark.parametrize("border", ["both", "zones"])
def test_a_page_follows_the_settings_of_the_border(tumbler: BuiltProject, border: Border) -> None:
    style = replace(STYLE, border=border)
    found = package(tumbler, style)
    page = found.page("4")
    (edge,) = groups(draw(tumbler, page).items, "border")
    texts = [item.text for item in edge.items if isinstance(item, Text)]
    assert "14" in texts and "K" in texts
    refs = [e.text for e in page.placed.entries if e.layer == "references" and e.text]
    assert refs
    numbers = {f"{n:02d}" for n in page.lines}
    if border == "zones":
        assert all(text.count("-") == 2 for text in refs if text.startswith("(4"))
    else:
        assert all(text.count("-") == 1 for text in refs if text.startswith("(4"))
    # The lines that a reference names are numbered only in the column beside the left rail.
    assert page.lines
    assert (numbers <= set(texts)) == (border == "both")
    # No place on the page depends on the form of the references.
    other = replace(style, border="zones" if border == "both" else "both")
    again = package(tumbler, other).page("4")
    assert [g.box for g in again.placed.glyphs] == [g.box for g in page.placed.glyphs]
    assert [f.box for f in again.figures] == [f.box for f in page.figures]


def test_a_ladder_sheet_is_the_page_that_the_grid_draws(
    tumbler: BuiltProject, pump: BuiltProject, tumbler_pages: Package
) -> None:
    for page in tumbler_pages.pages:
        extra = int(page.label.partition(".")[2] or 0)
        assert ladder_sheet(tumbler, page.number, extra=extra) == draw(tumbler, page)
    iec = PRESETS["iec"]
    for found in package(pump, iec).pages:
        assert ladder_sheet(pump, found.number, iec) == draw(pump, found)
    with pytest.raises(KeyError):
        ladder_sheet(tumbler, 4, extra=1)


def test_an_arrow_of_a_page_cut_names_the_arrow_on_the_other_page(tmp_path: Path) -> None:
    """Thirty rows take more than one page. Each arrow of a cut prints the place of its other end."""
    built = build_text(tmp_path, pages.panel(pages.block(1, 30)), "panel.py")[1]
    found = package(built)
    # The block holds no nested block and no Group, so the cut breaks it between rows and
    # warns.
    assert len(found.pages) > 1
    assert [f.code for f in found.findings] == ["block-split-between-rows"]
    assert [page.continued for page in found.pages] == [False] + [True] * (len(found.pages) - 1)
    cut_ends: dict[tuple[str, str, frozenset[NodeId]], str] = {}
    printed: dict[tuple[str, str, frozenset[NodeId]], str] = {}
    for page in found.pages:
        put = page.placed
        grid = put.grid
        assert not overlaps(put), page.label
        refs = {
            entry.at.glyph: entry.text
            for entry in put.entries
            if entry.layer == "references" and isinstance(entry.at, AtSlot) and entry.text
        }
        for index, glyph in enumerate(grid.glyphs):
            if glyph.kind not in CUT_KINDS:
                continue
            assert glyph.page is not None
            points = frozenset(
                port.point for at in cells_of(glyph) for port in grid.cells[at].ports if port.point
            )
            spot = xref.Spot(page.label, *put.middle(glyph.track, glyph.column))
            cut_ends[page.label, glyph.kind, points] = xref.cite(spot)
            printed[glyph.page, "from" if glyph.kind == "onward" else "onward", points] = refs[
                index
            ]
        (title,) = [
            item.text
            for item in groups(draw(built, page).items, "border")[0].items
            if isinstance(item, Text) and item.text.startswith("One")
        ]
        assert title == ("One (continued)" if page.continued else "One")
    assert cut_ends and printed == cut_ends


CROSSING = "a row too long for the sheet, seed 169"


def _crossings(grid: Grid) -> dict[frozenset[NodeId], int]:
    """Return how many tracks of *grid* each set of points leaves the page on, at its arrows."""
    crossing: dict[frozenset[NodeId], int] = {}
    for glyph in grid.glyphs:
        if glyph.kind == "onward":
            points = frozenset(
                port.point for at in cells_of(glyph) for port in grid.cells[at].ports if port.point
            )
            crossing[points] = crossing.get(points, 0) + 1
    return crossing


def test_an_arrow_of_a_cut_names_the_arrow_of_its_own_line() -> None:
    """A point crosses a cut on three tracks or more. Each arrow names the arrow on its track."""
    built = ferrule.build(shapes._record(SHAPES[CROSSING]))
    found = package(built)
    labels = [page.label for page in found.pages]
    first = next(
        label
        for label in labels
        if max(_crossings(found.page(label).placed.grid).values(), default=0) >= 3
    )
    pair = (first, labels[labels.index(first) + 1])
    places: dict[str, dict[int, str]] = {}
    said: dict[str, dict[int, str]] = {}
    crossing: dict[frozenset[NodeId], int] = {}
    for label in pair:
        put = found.page(label).placed
        grid = put.grid
        refs = {
            entry.at.glyph: entry.text
            for entry in put.entries
            if entry.layer == "references" and isinstance(entry.at, AtSlot) and entry.text
        }
        for index, glyph in enumerate(grid.glyphs):
            if glyph.kind in CUT_KINDS and glyph.page in pair:
                spot = xref.Spot(label, *put.middle(glyph.track, glyph.column))
                places.setdefault(label, {})[glyph.track] = xref.cite(spot)
                said.setdefault(label, {})[glyph.track] = refs[index]
                if label == first:
                    points = frozenset(
                        port.point
                        for at in cells_of(glyph)
                        for port in grid.cells[at].ports
                        if port.point
                    )
                    crossing[points] = crossing.get(points, 0) + 1
    second = pair[1]
    assert max(crossing.values()) >= 3 and len(said[first]) >= 3
    assert said[first] == places[second] and said[second] == places[first]


# ── No reference outgrows its stand-in, and no text leaves the frame ──


# The usual run checks every page case and one shape. Some page cases draw a block on several
# pages and sheets, and there a reference lists several figures.
@pytest.mark.parametrize("name", sweep(DRAWINGS, {CROSSING, *set(DRAWINGS) - set(SHAPES)}))
@WAYS
def test_each_reference_fits_its_stand_in_and_each_text_stays_in_the_frame(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, flow: Flow
) -> None:
    """The cut measures a page with a stand-in for each reference, so no reference may print wider.

    The test records the entries that `package()` places each page with.
    It compares each reference that the page prints with the stand-in at
    the same index. A reference beside a part of a block lists the figure on
    each page whose rows draw the part, so its stand-in needs room for each.

    A text of the rows may reach past the border only on a page that an
    error of the package reports.
    """
    stand_ins: dict[str, tuple[Entry, ...]] = {}

    def recorded(grid: Grid, *args: Any, **kwargs: Any) -> Placed:
        if not grid.cells:
            # A page with no rows, such as one that has only the tables of a sheet.
            return place(grid, *args, **kwargs)
        assert grid.label not in stand_ins, grid.label
        found = place(grid, *args, **kwargs)
        stand_ins[grid.label] = found.entries
        return found

    monkeypatch.setattr(ferrule.grid.page, "place", recorded)
    if name in SHAPES:
        built = ferrule.build(shapes._record(SHAPES[name]))
    else:
        built = build_text(tmp_path, DRAWINGS[name], "panel.py")[1]
    found = package(built, directed(STYLE, flow))
    edges = frame.Frame(STYLE)
    inner, foot = edges.inner, edges.title.y
    errors = [f for f in found.findings if f.level == "error"]
    for page in found.pages:
        put = page.placed
        placed = stand_ins[page.label] if put.grid.cells else ()
        for entry, stand_in in zip(put.entries, placed, strict=True):
            if entry.layer != "references":
                continue
            wide = fonts.text_width(stand_in.text, "xref", STYLE)
            assert fonts.text_width(entry.text, "xref", STYLE) <= wide + 0.01, (
                page.label,
                entry.text,
            )
        if errors:
            continue
        for text in (text for one in put.puts for text in one.texts):
            box = fonts.text_box(text.x, text.y, text.text, text.role, text.anchor, STYLE)
            assert inner.x - 0.01 <= box.x, (page.label, text.text)
            assert box.x + box.w <= inner.x + inner.w + 0.01, (page.label, text.text)
            assert inner.y - 0.01 <= box.y and box.y + box.h <= foot + 0.01, (
                page.label,
                text.text,
            )


# ── The order of the glyphs of a grid ─────────────────────────────────


@WAYS
def test_the_pages_do_not_depend_on_the_order_of_the_glyphs_of_a_grid(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, tumbler: BuiltProject, flow: Flow
) -> None:
    """`package()` gives the same pages when each grid lists its glyphs, cells and stubs in another order."""

    def shown(found: Package) -> list[tuple]:
        return [
            (page.label, picture(page.placed), page.figures, page.lines) for page in found.pages
        ]

    def shuffled(
        built: BuiltProject, sheet: BuiltSheet, style: Style = STYLE, **asked: Any
    ) -> Grid:
        return permuted(composed(built, sheet, style, **asked), sheet.number)

    crossing = ferrule.build(shapes._record(SHAPES[CROSSING]))
    thirty = build_text(tmp_path, pages.panel(pages.block(1, 30)), "panel.py")[1]
    for built in (tumbler, crossing, thirty):
        usual = package(built, directed(STYLE, flow))
        with monkeypatch.context() as patch:
            patch.setattr(ferrule.grid.page, "composed", shuffled)
            other = package(built, directed(STYLE, flow))
        assert shown(other) == shown(usual)
        assert sorted(map(repr, other.findings)) == sorted(map(repr, usual.findings))


def test_a_page_with_no_rows_has_a_border(tumbler: BuiltProject, tumbler_pages: Package) -> None:
    # Page 3.1 has the tables of sheet 3, and sheet 9 has only cables.
    for label in ("3.1", "9"):
        page = tumbler_pages.page(label)
        assert not page.placed.grid.glyphs
        scene = draw(tumbler, page)
        assert len(groups(scene.items, "border")) == 1


def test_any_layer_can_put_a_text_with_the_comments(tumbler: BuiltProject) -> None:
    """`AtComment(track)` is a place of a track, also when no `comment()` describes a row there."""
    sheet = next(s for s in ladders(tumbler) if s.number == 6)
    grid = composed(tumbler, sheet)
    put = placed(tumbler, sheet, STYLE)
    assert not [entry for entry in put.entries if isinstance(entry.at, AtComment)]
    track = next(glyph.track for glyph in grid.glyphs if glyph.kind == "end")
    more = place(grid, (*put.entries, Entry("references", AtComment(track), "1 2 3")), STYLE)
    (text,) = more.puts[-1].texts
    assert text.x >= max(g.box.x + g.box.w for g in more.glyphs if g is not None)
    assert not overlaps(more)


# ── The text of a reference takes the place of its stand-in ───────────


def test_a_reference_takes_the_place_of_its_stand_in(tumbler_pages: Package) -> None:
    """No text of a page of Tumbler lies on another, with every reference printed."""
    for page in tumbler_pages.pages:
        assert not overlaps(page.placed), page.label


def test_another_text_keeps_the_place_and_the_alignment_of_an_entry(
    tumbler: BuiltProject,
) -> None:
    sheet = next(s for s in tumbler.sheets if s.number == 6)
    put = placed(tumbler, sheet, STYLE)
    index, old = next(
        (i, p) for i, p in enumerate(put.puts) if len(p.texts) == 1 and len(p.texts[0].text) > 2
    )
    entry = put.entries[old.entry]
    again = reworded(put, {old.entry: replace(entry, text="x")})
    (text,) = again.puts[index].texts
    assert (text.x, text.y, text.anchor, text.text) == (
        old.texts[0].x,
        old.texts[0].y,
        old.texts[0].anchor,
        "x",
    )
    assert again.entries[old.entry].text == "x"
    assert [g.box for g in again.glyphs] == [g.box for g in put.glyphs]
    gone = reworded(put, {old.entry: replace(entry, text="")})
    assert not gone.puts[index].texts


# ── A device with an earth pin that no symbol draws ───────────────────

EARTH = """
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load

class Heater(Device):
    element = Load("1", Return("2"), symbol="valve", default=True)
    earth = Earth("E")

P, N = Rail.supply("24vdc", "0vdc")
PE = Rail.earth("PE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=1)
    HTR1 = Heater("HTR1").pin(Earth, PE).pin(Return, N)
with Sheet("S"):
    with power(P):
        with wire(CB1): load(HTR1)
"""


def test_an_earth_pin_that_no_symbol_draws_is_a_warning(tmp_path: Path) -> None:
    """The page still draws, and the finding names the pin, the rail and the symbols that have an earth pin."""
    # The pin has the name of the rail, so the finding gives the device beside it.
    built = build_text(tmp_path, EARTH.replace('Earth("E")', 'Earth("PE")'), "panel.py")[1]
    found = package(built)
    (warning,) = [f for f in found.findings if f.code == "earth-not-drawn"]
    assert warning.level == "warning"
    assert warning.problem == (
        "no symbol of HTR1 has an earth pin, so no sheet draws the wire from HTR1:PE to PE"
    )
    assert "motor" in warning.hint
    # The warning names the wire, so no info names it again.
    assert "wire-not-drawn" not in {f.code for f in found.findings}
    assert Path(warning.where.file).name == "panel.py"
    assert draw(built, found.pages[0]).items


def test_an_earth_warning_does_not_hide_the_wire_of_another_device_of_the_line(
    tmp_path: Path,
) -> None:
    """One line grounds both devices. The warning names HTR1 only, and no `show=` lists VFD1."""
    text = EARTH.replace(
        'HTR1 = Heater("HTR1").pin(Earth, PE).pin(Return, N)',
        'HTR1, VFD1 = Heater("HTR1").pin(Earth, PE).pin(Return, N), Drive("VFD1").pin(Earth, PE)\n'
        '    VFD1.spare("R/L1", "S/L2", "T/L3", "U/T1", "V/T2", "W/T3")',
    )
    built = build_text(tmp_path, text, "panel.py")[1]
    assert built.errors == []
    found = package(built).findings
    (warning,) = [f for f in found if f.code == "earth-not-drawn"]
    assert "HTR1" in warning.problem
    (info,) = [f for f in found if f.code == "wire-not-drawn"]
    assert "from PE to VFD1:PE" in info.problem and "HTR1" not in info.problem


@pytest.mark.parametrize("symbol_set", sorted(symbols.SYMBOLS))
def test_the_hint_of_an_earth_pin_lists_the_symbols_of_the_set_of_the_page(
    tmp_path: Path, symbol_set: SymbolSet
) -> None:
    style = replace(STYLE, symbol_set=symbol_set)
    built = build_text(tmp_path, EARTH, "panel.py")[1]
    (warning,) = [f for f in package(built, style).findings if f.code == "earth-not-drawn"]
    earthed = [
        name
        for name in sorted(symbols.SYMBOLS[symbol_set])
        if "earth" in symbols.stubs(name, 1, style)
    ]
    assert earthed and f"an earth pin: {', '.join(earthed)}." in warning.hint


def test_an_earth_pin_that_a_symbol_draws_is_no_finding(tumbler_pages: Package) -> None:
    assert not [f for f in tumbler_pages.findings if f.code == "earth-not-drawn"]


@pytest.mark.hypothesis
def test_every_shape_is_a_package() -> None:
    """Each drawing of the shapes makes pages, and each page draws."""
    for name, source in SHAPES.items():
        built = ferrule.build(shapes._record(source))
        found = package(built)
        assert found.pages, name
        for page in found.pages:
            assert draw(built, page).items, name


@pytest.mark.parametrize("pages", [1, 2])
@pytest.mark.parametrize("flow", [LEVEL, UPRIGHT], ids=["level", "upright"])
def test_a_crowded_place_is_a_warning_at_the_row_that_holds_it(
    flow: Flow, pages: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    # LS2 starts under LS1 on the second line of CB1, where its tag has no room.
    monkeypatch.setattr(_Composer, "_free", lambda self, item, at, column: at)
    monkeypatch.setattr(_Placer, "lacks", lambda *_: {})
    built = ferrule.build(shapes._record(SHAPES["one-line or after a three-line part"]))
    style = directed(STYLE, flow)
    if pages == 2:
        # The sheet has no room for the second motor, so a cut makes the page of LS1 and LS2.
        style = sized(style, **{flow.xy("width", "height")[1]: 270})
    drawn = package(built, style)
    assert len(drawn.pages) == pages
    found = [f for f in drawn.findings if f.code == "page-crowded"]
    assert {f.level for f in found} == {"warning"}
    assert all(f.problem.startswith("on page 2, ") for f in found)
    assert any('"LS2" stands on ' in f.problem for f in found)
    # The line of the drawing that holds "with wire(CB1, Or(LS1, LS2))".
    assert {f.where.line for f in found} == {16}


def test_a_crowded_reference_is_quoted_as_the_page_prints_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The finding is made from the final text, and not from the stand-in that kept its room."""
    # The terminal X1 1 stands close under the reference of a breaker.
    monkeypatch.setattr(_Composer, "_free", lambda self, item, at, column: at)
    monkeypatch.setattr(_Placer, "lacks", lambda *_: {})
    crowded = "a one-line branch and a name beside a breaker of three poles, issue 235"
    drawn = package(ferrule.build(shapes._record(SHAPES[crowded])), PRESETS["us"])
    (said,) = [f.problem for f in drawn.findings if f.code == "page-crowded" and "(" in f.problem]
    (quoted,) = re.findall(r'"(\([^"]*\))"', said)
    printed = {t.text for page in drawn.pages for put in page.placed.puts for t in put.texts}
    assert quoted in printed
    assert quoted != xref.NOT_DRAWN


@pytest.mark.parametrize("preset", sorted(PRESETS))
@WAYS
def test_tumbler_has_these_pages_in_each_preset(
    tumbler: BuiltProject, preset: str, flow: Flow
) -> None:
    """Sheet 2 holds the motors' power and, under it, the transformer's control row.

    Both fit on one page, so the sheet is one page. The ten rows of sheet 4 don't fit side by side
    on an upright page, with the names of their terminals, so it has a second page there.
    """
    found = package(tumbler, directed(PRESETS[preset], flow))
    at = TUMBLER_PAGES.index("5")
    more = [*TUMBLER_PAGES[:at], "4.1", *TUMBLER_PAGES[at:]]
    assert [page.label for page in found.pages] == (more if flow == UPRIGHT else TUMBLER_PAGES)
    assert found.findings == ()


# The first sheet is one page, so one pass settles it. The rows of the second sheet need two
# pages, and the number of the second page is wider than the first pass counted.
SETTLES_SECOND = """from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    PLC1 = C0_10DD2E_D("PLC1", "PLC").spare()
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    L = {n: PilotLight(f"L{n}") for n in range(1, 31)}
with Sheet("Relays"):
    with power(P, ret=N1): load(R1)
with Sheet("PLC"):
    with power(P, ret=N1):
        with wire(PLC1.y[1]): load(R2)
""" + "".join(f"        load(L[{n}])\n" for n in range(1, 31))


def test_pages_that_do_not_settle_draw_with_an_error_at_the_first_sheet_that_still_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = build_text(tmp_path, SETTLES_SECOND, "panel.py")[1]
    settled = package(built)
    assert "pages-not-settled" not in {f.code for f in settled.findings}
    monkeypatch.setattr(ferrule.grid.page, "_PASSES", 1)
    found = package(built)
    assert [page.label for page in found.pages] == [page.label for page in settled.pages]
    (error,) = [f for f in found.findings if f.level == "error"]
    assert error.code == "pages-not-settled"
    first, second = built.sheets
    where = error.frames[0].where
    assert (where.file, where.line) == (second.file, second.line)
    assert where.line != first.line


def _mistakes() -> dict[str, str]:
    """Return the drawing of each mistake that the tests of the build make, by a name.

    The build reports each of them with a finding. The line-count cases
    name fewer places than the row has lines, down to none.
    """
    import test_cables as cables
    import test_feed as feed
    import test_strips as strips

    found = {f"cables, {name}": text for name, text in cables.MISTAKE_DRAWINGS.items()}
    found |= {f"strips, {name}": text for name, text in strips.MISTAKE_TEXTS.items()}
    found |= {f"feed, {name}": case[0] for name, case in feed.FEED_MISTAKES.items()}
    two = "with PANEL: T1, T2 = (Strip(t, T=Terminals(1)) for t in ('T1', 'T2'))\n"
    for item in ("()", "(T1[1],)", "(T1[1], T2[1], T1[1])"):
        sheet = f"with power(L1, L2, L3):\n    with wire({item}): load(MTR1)"
        found[f"line count, wire({item})"] = cables.drawing(cables.MOTOR1, sheet, two)
    for item in ("feed(())", "feed(TB[()])"):
        sheet = f"with power(P):\n    load(R1)\n    {item}"
        found[f"line count, {item}"] = cables.drawing(cables.R1N, sheet, cables.BOARD)
    return found


MISTAKES = _mistakes()


@pytest.mark.parametrize("name", MISTAKES)
def test_the_package_draws_the_build_of_each_mistake(tmp_path: Path, name: str) -> None:
    """`ferrule check` draws every build, so the pages of a build with errors must draw too."""
    path = tmp_path / "panel.py"
    path.write_text(MISTAKES[name], encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert built.findings, name
    for page in package(built).pages:
        draw(built, page)
