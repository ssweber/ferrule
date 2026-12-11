"""Check the whole pages that the grid draws (`ferrule.grid.page`, `ferrule.grid.refs`, `ferrule.frame`).

`package()` gives each page its rows, its figures, its cross-references
and the lines that its border numbers. The tests compare the references
of Tumbler with those of `ferrule.layout`, which draws the pages of every
output. A reference by line names another line in the grid than in the
layout, because the grid gives a name above a rail a track of its own. So
the tests compare what each reference names, and not its text: they find
the part, the terminal or the arrow that stands at the place that the
text names.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

import pytest
import test_pages as pages
import test_shapes as shapes
from test_build import build_text
from test_cut import DRAWINGS, sweep
from test_grid import PUMP, SHAPES, TUMBLER, ladders
from test_place import WAYS, permuted, picture

import ferrule
import ferrule.grid.page
from ferrule import figures, fonts, frame, symbols, xref
from ferrule.built import BuiltProject, BuiltSheet
from ferrule.grid.cells import CUT_KINDS, NAME_KINDS, Grid, cells_of, parts_of
from ferrule.grid.layers import AtEnd, AtSlot, Entry
from ferrule.grid.page import Package, draw, package
from ferrule.grid.place import overlaps, place, reworded
from ferrule.grid.refs import PART_KINDS, end, entries, room
from ferrule.grid.sheet import composed, placed
from ferrule.ladder import draw_sheet, ladder_sheet
from ferrule.layout import Placements, layout, line_span
from ferrule.scene import Group, Item, Text
from ferrule.style import IEC, PRESETS, STYLE, US, Border, Style, SymbolSet, Texts
from ferrule.svg import svg

# What a reference names: the name of each thing that stands at the place of its text.
Named = tuple[str, ...]
# The references of one part on one page: (mark, what the line names) for each line.
Lines = list[tuple[str | None, Named]]


@pytest.fixture(scope="module")
def tumbler() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER))


@pytest.fixture(scope="module")
def pump() -> BuiltProject:
    return ferrule.build(ferrule.record(PUMP))


@pytest.fixture(scope="module")
def tumbler_pages(tumbler: BuiltProject) -> Package:
    return package(tumbler)


PLAIN = Style()
"""The style with no look, whose sizes the layout was made for."""


@pytest.fixture(scope="module")
def tumbler_today(tumbler: BuiltProject) -> Placements:
    """Return the layout of Tumbler, in the style with no look that the layout was made for."""
    return layout(tumbler, PLAIN)


# ── What a reference names ────────────────────────────────────────────

Places = dict[str, list[xref.Spot]]


def named(text: str, among: Iterable[str], places: Places, style: Style = STYLE) -> Named:
    """Return the name of each thing of *among* that has a place which *text* names.

    A text that names no place, such as "(not drawn)", is returned as it is.
    """
    if text in (xref.NOT_DRAWN, xref.SPARE):
        return (text,)
    return tuple(
        sorted(
            name
            for name in among
            if any(xref.cite(spot, style) == text for spot in places.get(name, ()))
        )
    )


def candidates(key: xref.Key, moves: xref.Moves) -> list[str]:
    """Return the name of each part that a reference under part *key* can name."""
    device, _ = key
    if key in moves.moved:
        return [f"{device}.{part}" for part in moves.moved[key]]
    if key in moves.operator:
        return [f"{device}.{moves.operator[key]}"]
    return []


def references_today(
    built: BuiltProject, plans: Placements, style: Style = STYLE
) -> tuple[dict[tuple[str, str], list[Lines]], dict[tuple[str, str], list[Named]]]:
    """Return what each reference of the layout names.

    The first value holds the lines under each part, by (page, part). A
    part that a page draws twice has two lists. The second value holds
    what the text after each arrow names, by (page, point).
    """
    moves = xref.Moves(built)
    places: Places = {}
    arrows: Places = {}
    for plan in plans.sheets:
        for part in plan.parts:
            if part.kind == "part" and part.ref.part is not None:
                box = part.box
                spot = xref.Spot(plan.label, box.x + box.w / 2, box.y + box.h / 2, part.ys[0])
                places.setdefault(f"{part.ref.device}.{part.ref.part}", []).append(spot)
        for label in plan.labels:
            if label.arrow is not None and label.arrow.spot is not None:
                for point in label.arrow.points:
                    arrows.setdefault(f"{label.arrow.side} {point}", []).append(label.arrow.spot)
        for figure in plan.figures:
            for terminal in figure.terminals:
                name = f"{figure.device}:{terminal.pin}"
                places.setdefault(name, []).append(figures.spot(plan.label, terminal))
    under: dict[tuple[str, str], list[Lines]] = {}
    after: dict[tuple[str, str], list[Named]] = {}
    for plan in plans.sheets:
        for part in plan.parts:
            if part.kind != "part" or not part.refs:
                continue
            key = (part.ref.device, part.ref.part or "")
            lines: Lines = []
            for ref in part.refs:
                if ref.figure:
                    among = [at.pin for line in part.ref.pins for at in line]
                    lines.append(("figure", named(ref.text, among, places, style)))
                else:
                    among = candidates(key, moves)
                    lines.append((ref.contact, named(ref.text, among, places, style)))
            under.setdefault((plan.label, f"{key[0]}.{key[1]}"), []).append(lines)
        # The layout prints the references of an arrow as a label of their own, after the
        # label that holds the arrow.
        texts = [label for label in plan.labels if label.role == "xref"]
        for label in plan.labels:
            if label.arrow is None or label.arrow.pair is not None:
                continue
            other = "from" if label.arrow.side == "to" else "to"
            among = [f"{other} {point}" for point in label.arrow.points]
            for text in texts:
                if text.point == label.point and text is not label:
                    got = tuple(
                        name for word in cites(text.text) for name in named(word, among, arrows)
                    )
                    for point in sorted(label.arrow.points):
                        after.setdefault((plan.label, point), []).append(got)
    return under, after


def cites(text: str) -> list[str]:
    """Return each reference of *text*, which holds references with a space between them."""
    return [word if word.endswith(")") else word + ")" for word in text.split(") ") if word]


def references_of(
    built: BuiltProject, pages: Package, style: Style = STYLE
) -> tuple[dict[tuple[str, str], list[Lines]], dict[tuple[str, str], list[Named]]]:
    """Return what each reference of *pages* names, as `references_today()` does for the layout.

    The place of each part, each arrow and each terminal is read here
    from the placed pages and the figures, and not from the module that
    wrote the references.
    """
    moves = xref.Moves(built)
    places: Places = {}
    arrows: Places = {}
    for page in pages.pages:
        put = page.placed
        grid = put.grid
        for index, glyph in enumerate(grid.glyphs):
            box = put.glyphs[index].box
            if glyph.kind in PART_KINDS and glyph.device is not None and glyph.part is not None:
                line = put.middle(glyph.track, glyph.column)[1]
                spot = xref.Spot(page.label, box.x + box.w / 2, box.y + box.h / 2, line)
                places.setdefault(f"{glyph.device}.{glyph.part}", []).append(spot)
            found = end(grid, index)
            if found is not None and found.pair is None:
                spot = xref.Spot(page.label, *put.middle(glyph.track, glyph.column))
                for point in found.points:
                    arrows.setdefault(f"{found.side} {point}", []).append(spot)
        for figure in page.figures:
            for terminal in figure.terminals:
                name = f"{figure.device}:{terminal.pin}"
                places.setdefault(name, []).append(figures.spot(page.label, terminal))
    under: dict[tuple[str, str], list[Lines]] = {}
    after: dict[tuple[str, str], list[Named]] = {}
    for page in pages.pages:
        put = page.placed
        grid = put.grid
        by_glyph: dict[int, list[Entry]] = {}
        for entry in put.entries:
            if entry.layer == "references" and isinstance(entry.at, AtSlot) and entry.text:
                by_glyph.setdefault(entry.at.glyph, []).append(entry)
        for index, found in sorted(by_glyph.items()):
            glyph = grid.glyphs[index]
            if glyph.kind in PART_KINDS:
                assert glyph.device is not None
                key = (glyph.device, glyph.part or "")
                lines: Lines = []
                for entry in found:
                    if entry.mark == "figure":
                        among = [
                            port.pin
                            for at in cells_of(glyph)
                            for port in grid.cells[at].ports
                            if port.pin is not None
                        ]
                    else:
                        among = candidates(key, moves)
                    lines.append((entry.mark, named(entry.text, among, places, style)))
                under.setdefault((page.label, f"{key[0]}.{key[1]}"), []).append(lines)
                continue
            own = end(grid, index)
            if own is None or own.pair is not None:
                continue
            other = "from" if own.side == "to" else "to"
            among = [f"{other} {point}" for point in own.points]
            (entry,) = found
            got = tuple(name for word in cites(entry.text) for name in named(word, among, arrows))
            for point in sorted(own.points):
                after.setdefault((page.label, point), []).append(got)
    return under, after


def test_a_reference_names_what_the_layout_names_for_the_same_part(
    tumbler: BuiltProject, tumbler_pages: Package, tumbler_today: Placements
) -> None:
    """Each line under a part of Tumbler names the part or the terminal that the layout's line names.

    The layout fuses the boxes of a block device that stand in one column
    into a slice, and prints one line under the slice. The grid draws
    each box with its own line, so the boxes of a slice are left out
    here, and `test_each_box_of_a_block_device_names_its_figure` checks
    them.
    """
    today, _ = references_today(tumbler, tumbler_today, PLAIN)
    mine, _ = references_of(tumbler, tumbler_pages)
    sliced = {
        (plan.label, name) for plan in tumbler_today.sheets for s in plan.slices for name in s.names
    }
    assert sliced
    assert today
    for key, lines in today.items():
        if key in sliced:
            continue
        assert sorted(mine[key]) == sorted(lines), key
    assert {key for key in mine if key not in sliced} == {key for key in today if key not in sliced}
    # A line names one thing: the place of its text holds one of the parts that it can name.
    for key, found in mine.items():
        for lines in found:
            for _, names in lines:
                assert len(names) == 1, (key, names)


def test_the_text_after_an_arrow_names_the_arrows_that_the_layout_names(
    tumbler: BuiltProject, tumbler_pages: Package, tumbler_today: Placements
) -> None:
    _, today = references_today(tumbler, tumbler_today, PLAIN)
    _, mine = references_of(tumbler, tumbler_pages)
    assert today
    assert {key: sorted(found) for key, found in mine.items()} == {
        key: sorted(found) for key, found in today.items()
    }
    for found in mine.values():
        for names in found:
            assert names


def test_each_box_of_a_block_device_names_its_figure(
    tumbler: BuiltProject, tumbler_pages: Package
) -> None:
    """Each screw cell of a block device has a figure on its page, or a line that names the figure's page."""
    blocks = {device.tag for device in tumbler.devices if device.drawn_as == "block"}
    ids = figures.pin_ids(tumbler)
    home = {
        (figure.device, terminal.pin): page.label
        for page in tumbler_pages.pages
        for figure in page.figures
        for terminal in figure.terminals
    }
    count = 0
    for page in tumbler_pages.pages:
        grid = page.placed.grid
        here = {figure.device for figure in page.figures}
        refs = {
            entry.at.glyph: entry
            for entry in page.placed.entries
            if entry.layer == "references" and isinstance(entry.at, AtSlot) and entry.text
        }
        for index, glyph in enumerate(grid.glyphs):
            if glyph.device not in blocks or glyph.kind in NAME_KINDS:
                continue
            # A span draws several parts and names the figure of its first.
            count += len(parts_of(glyph))
            if glyph.device in here:
                continue
            pins = [
                ids[port.pin]
                for at in cells_of(glyph)
                for port in grid.cells[at].ports
                if port.pin in ids
            ]
            pages = {home[key] for key in pins if key in home}
            assert pages, f"no figure draws a pin of {glyph.text} of page {page.label}"
            entry = refs.get(index)
            assert entry is not None, f"{glyph.text} of page {page.label} prints no reference"
            assert any(entry.text.startswith(f"({label}-") for label in pages), entry.text
    assert count > 20


def test_a_zone_of_a_figure_names_the_first_row_of_its_pin(
    tumbler: BuiltProject, tumbler_pages: Package
) -> None:
    ids = figures.pin_ids(tumbler)
    rows: dict[tuple[str, str], list[str]] = {}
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
                    if port.pin in ids:
                        rows.setdefault(ids[port.pin], []).append(xref.cite(spot))
    zones = 0
    for page in tumbler_pages.pages:
        for figure in page.figures:
            for terminal in figure.terminals:
                if terminal.zone is None:
                    continue
                zones += 1
                found = rows.get((figure.device, terminal.pin))
                assert terminal.zone.text == (found[0] if found else xref.NOT_DRAWN)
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


def test_every_sheet_of_tumbler_is_a_page_with_the_figures_of_the_layout(
    tumbler: BuiltProject, tumbler_pages: Package, tumbler_today: Placements
) -> None:
    assert [page.label for page in tumbler_pages.pages] == [
        plan.label for plan in tumbler_today.sheets
    ]
    for page, plan in zip(tumbler_pages.pages, tumbler_today.sheets, strict=True):
        assert [f.device for f in page.figures] == [f.device for f in plan.figures]
        assert not page.placed.problems
    assert not tumbler_pages.findings


@pytest.mark.parametrize("upright", [False, True], ids=["level", "upright"])
def test_every_page_of_tumbler_and_the_pump_draws_whole(
    tumbler: BuiltProject, pump: BuiltProject, upright: bool
) -> None:
    for built in (tumbler, pump):
        found = package(built, upright=upright)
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
    "level numbers": replace(STYLE, texts=Texts(upright_numbers="level")),
    "pins right": replace(STYLE, texts=Texts(upright_pins="right")),
    "split": replace(STYLE, texts=Texts(terminals="split")),
    "no look": Style(),
}
"""Each preset, a style for each value of a text setting that the default does not have, and the style with no look."""


@pytest.mark.parametrize("name", TEXTS)
@pytest.mark.parametrize("upright", [False, True], ids=["level", "upright"])
def test_every_page_draws_with_each_preset_and_each_text_setting(
    tumbler: BuiltProject, pump: BuiltProject, upright: bool, name: str
) -> None:
    """Each page draws, and the placement reports each text that stands on another thing."""
    style = TEXTS[name]
    turned = 0
    for built in (tumbler, pump):
        found = package(built, style, upright)
        assert [page.number for page in found.pages if not page.continued] == [
            sheet.number for sheet in built.sheets
        ]
        for page in found.pages:
            put = page.placed
            assert [each for each in overlaps(put) if not each.tight] == []
            tight = [p for p in put.problems if p.kind == "crowded" and " stands on " in p.text]
            assert len(tight) == sum(1 for each in overlaps(put) if each.tight)
            # Each crowded place is a warning of the package, which names the page.
            crowded = [f for f in found.findings if f.code == "page-crowded"]
            said = [f for f in crowded if f.problem.startswith(f"on page {page.label}, ")]
            assert len(said) == len(put.problems)
            assert {f.level for f in crowded} <= {"warning"}
            if not upright:
                assert not put.problems
            numbers = [t for each in put.puts for t in each.texts if t.role == "number"]
            turns = upright and style.texts.upright_numbers == "turned"
            assert {t.angle for t in numbers} <= ({-90} if turns else {0})
            drawn = svg(draw(built, page, style))
            assert drawn.count("rotate(-90") >= len(numbers) * turns
            turned += len(numbers) * turns
    assert (turned > 0) == (upright and style.texts.upright_numbers == "turned")


def test_the_border_of_a_page_is_the_border_that_the_layout_draws(
    tumbler: BuiltProject, tumbler_pages: Package, tumbler_today: Placements
) -> None:
    """Both paths draw the border with `frame.border()`. Only the lines that they number differ.

    The layout numbers the lines from the top of its rails. The grid
    numbers them from the top of the room for the rows (`Frame.span`),
    where the name of a rail can stand.
    """
    span = frame.Frame(STYLE).span
    assert span[0] <= line_span(STYLE)[0] and span[1] == line_span(STYLE)[1]
    for page, plan in zip(tumbler_pages.pages, tumbler_today.sheets, strict=True):
        (today,) = groups(draw_sheet(tumbler, plan, PLAIN).items, "border")
        shared = frame.border(
            tumbler.project, plan.title, plan.label, False, plan.lines, line_span(PLAIN), PLAIN
        )
        assert tuple(shared) == today.items
        (mine,) = groups(draw(tumbler, page).items, "border")
        grid = page.placed.grid
        assert mine.items == tuple(
            frame.border(tumbler.project, grid.title, grid.label, False, page.lines, span, STYLE)
        )


@pytest.mark.parametrize("border", [US, IEC], ids=["us", "iec"])
def test_a_page_follows_the_settings_of_the_border(tumbler: BuiltProject, border: Border) -> None:
    style = replace(STYLE, border=border)
    found = package(tumbler, style)
    page = found.page("4")
    (edge,) = groups(draw(tumbler, page, style).items, "border")
    texts = [item.text for item in edge.items if isinstance(item, Text)]
    assert "14" in texts and "K" in texts
    refs = [e.text for e in page.placed.entries if e.layer == "references" and e.text]
    assert refs
    numbers = {f"{n:02d}" for n in page.lines}
    if border.cites == "zone":
        assert all(text.count("-") == 2 for text in refs if text.startswith("(4"))
    else:
        assert all(text.count("-") == 1 for text in refs if text.startswith("(4"))
    # The lines that a reference names are numbered only in the column beside the left rail.
    assert page.lines
    assert (numbers <= set(texts)) == border.rail_lines
    # No place on the page depends on the form of the references.
    other = replace(
        style, border=replace(border, cites="zone" if border.cites == "line" else "line")
    )
    again = package(tumbler, other).page("4")
    assert [g.box for g in again.placed.glyphs] == [g.box for g in page.placed.glyphs]
    assert [f.box for f in again.figures] == [f.box for f in page.figures]


def test_a_ladder_sheet_is_the_page_that_the_grid_draws(
    tumbler: BuiltProject, pump: BuiltProject, tumbler_pages: Package
) -> None:
    for page in tumbler_pages.pages:
        assert ladder_sheet(tumbler, page.number) == draw(tumbler, page)
    iec = PRESETS["iec"]
    for found in package(pump, iec).pages:
        assert ladder_sheet(pump, found.number, iec) == draw(pump, found, iec)
    with pytest.raises(KeyError):
        ladder_sheet(tumbler, 4, extra=1)


def test_an_arrow_of_a_page_cut_names_the_arrow_on_the_other_page(tmp_path: Path) -> None:
    """Thirty rows take more than one page. Each arrow of a cut prints the place of its other end."""
    built = build_text(tmp_path, pages.panel(pages.block(1, 30)), "panel.py")[1]
    found = package(built)
    assert len(found.pages) > 1 and not found.findings
    assert [page.continued for page in found.pages] == [False] + [True] * (len(found.pages) - 1)
    cut_ends: dict[tuple[str, str, frozenset[str]], str] = {}
    printed: dict[tuple[str, str, frozenset[str]], str] = {}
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


def _crossings(grid: Grid) -> dict[frozenset[str], int]:
    """Return how many tracks of *grid* each set of points leaves the page on, at its arrows."""
    crossing: dict[frozenset[str], int] = {}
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
    crossing: dict[frozenset[str], int] = {}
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


@pytest.mark.parametrize("name", sweep(DRAWINGS, {CROSSING, "page case: thirty rows"}))
@WAYS
def test_each_reference_fits_its_stand_in_and_each_text_stays_in_the_frame(
    tmp_path: Path, name: str, upright: bool
) -> None:
    """The cut measures a page with a stand-in for each reference, so no reference may print wider.

    A text of the rows may reach past the border only on a page that an
    error of the package reports.
    """
    if name in SHAPES:
        built = ferrule.build(shapes._record(SHAPES[name]))
    else:
        built = build_text(tmp_path, DRAWINGS[name], "panel.py")[1]
    found = package(built, STYLE, upright)
    grids = [composed(built, sheet) for sheet in built.sheets]
    held = room(built, grids, {page.label for page in found.pages})
    edges = frame.Frame(STYLE)
    inner, foot = edges.inner, edges.title.y
    errors = [f for f in found.findings if f.level == "error"]
    for page in found.pages:
        put = page.placed
        stand_ins = entries(put.grid, built, held)[0]
        for entry, stand_in in zip(put.entries, stand_ins, strict=True):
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
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, tumbler: BuiltProject, upright: bool
) -> None:
    """`package()` gives the same pages when each grid lists its glyphs, cells and stubs in another order."""

    def shown(found: Package) -> list[tuple]:
        return [
            (page.label, picture(page.placed), page.figures, page.lines) for page in found.pages
        ]

    def shuffled(built: BuiltProject, sheet: BuiltSheet, style: Style = STYLE) -> Grid:
        return permuted(composed(built, sheet, style), sheet.number)

    crossing = ferrule.build(shapes._record(SHAPES[CROSSING]))
    thirty = build_text(tmp_path, pages.panel(pages.block(1, 30)), "panel.py")[1]
    for built in (tumbler, crossing, thirty):
        usual = package(built, STYLE, upright)
        with monkeypatch.context() as patch:
            patch.setattr(ferrule.grid.page, "composed", shuffled)
            other = package(built, STYLE, upright)
        assert shown(other) == shown(usual)
        assert sorted(map(repr, other.findings)) == sorted(map(repr, usual.findings))


def test_a_sheet_with_no_rows_is_a_page_with_its_figures(
    tumbler: BuiltProject, tumbler_pages: Package
) -> None:
    for label in ("3", "9"):
        page = tumbler_pages.page(label)
        assert not page.placed.grid.glyphs
        scene = draw(tumbler, page)
        assert len(groups(scene.items, "border")) == 1


def test_the_band_at_the_end_of_a_track_is_empty_and_takes_an_entry(tumbler: BuiltProject) -> None:
    """`AtEnd(track)` is the band past the last column. No layer uses it, and an entry there has a place."""
    sheet = next(s for s in ladders(tumbler) if s.number == 6)
    grid = composed(tumbler, sheet)
    put = placed(tumbler, sheet)
    assert not [entry for entry in put.entries if isinstance(entry.at, AtEnd)]
    track = next(glyph.track for glyph in grid.glyphs if glyph.kind == "end")
    more = place(grid, (*put.entries, Entry("references", AtEnd(track), "1 2 3")))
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
    put = placed(tumbler, sheet)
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
from ferrule.hardware.generic import *

class Heater(Device):
    element = Load("1", Return("2"), symbol="valve", default=True)
    earth = Earth("E")

P, N = Rail("24vdc"), Rail("0vdc")
PE = Rail("PE", earth=True)
with Location("Main"):
    CB1 = Breaker("CB1", poles=1)
    HTR1 = Heater("HTR1").pin(Earth, PE).pin(Return, N)
with Sheet("S"):
    with power(P):
        with wire(CB1): load(HTR1)
"""


def test_an_earth_pin_that_no_symbol_draws_is_a_warning(tmp_path: Path) -> None:
    """The page still draws, and the finding names the pin, the rail and the symbols that have an earth pin."""
    built = build_text(tmp_path, EARTH, "panel.py")[1]
    found = package(built)
    (warning,) = [f for f in found.findings if f.code == "earth-not-drawn"]
    assert warning.level == "warning"
    assert "HTR1" in warning.problem and "PE" in warning.problem
    assert "motor" in warning.hint
    assert Path(warning.where.file).name == "panel.py"
    assert draw(built, found.pages[0]).items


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


def test_a_crowded_place_is_a_warning_at_the_row_that_holds_it(tumbler: BuiltProject) -> None:
    # Upright, the two names of the pins of the thermocouple on sheet 5 stand one line gap apart.
    (found,) = [f for f in package(tumbler, STYLE, True).findings if f.code == "page-crowded"]
    assert found.level == "warning"
    assert (Path(found.where.file).name, found.where.line) == ("tumbler.py", 122)
    assert found.problem.startswith("on page 5, ")


@pytest.mark.parametrize("preset", sorted(PRESETS))
@WAYS
def test_each_sheet_of_tumbler_is_one_page_in_each_preset(
    tumbler: BuiltProject, preset: str, upright: bool
) -> None:
    """Sheet 2 holds the motors' power and, under it, the transformer's control row.

    Both fit on one page, so the sheet is one page.
    """
    found = package(tumbler, PRESETS[preset], upright)
    assert [page.label for page in found.pages] == [str(sheet.number) for sheet in tumbler.sheets]


def test_pages_that_do_not_settle_draw_with_an_error(
    tumbler: BuiltProject, tumbler_pages: Package, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The first pass learns how wide the figures of Tumbler are, so one pass cannot settle it.
    assert "pages-not-settled" not in {f.code for f in tumbler_pages.findings}
    monkeypatch.setattr(ferrule.grid.page, "_PASSES", 1)
    found = package(tumbler)
    (error,) = [f for f in found.findings if f.level == "error"]
    assert error.code == "pages-not-settled"
    where = error.frames[0].where
    assert (where.file, where.line) in {(s.file, s.line) for s in tumbler.sheets}
    assert where.line > 0
    assert [page.label for page in found.pages] == [page.label for page in tumbler_pages.pages]


# The first sheet has no figure, so one pass settles its pages. The figure of PLC1 on the
# second sheet changes them.
SETTLES_SECOND = """from ferrule import *
from ferrule.hardware.generic import *
from ferrule.hardware.automationdirect import *

P, N1 = Rail("P"), Rail("N1")
with Location("Main"):
    PLC1 = Click("PLC1", "PLC", part="C0-10DD2E-D").unused()
    R1 = ControlRelay("R1").unused("contact")
    R2 = ControlRelay("R2").unused("contact")
with Sheet("Relays"):
    with power(P, ret=N1): load(R1)
with Sheet("PLC"):
    with power(P, ret=N1):
        with wire(PLC1.y[1]): load(R2)
"""


def test_pages_that_do_not_settle_point_at_the_first_sheet_that_still_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = build_text(tmp_path, SETTLES_SECOND, "panel.py")[1]
    assert "pages-not-settled" not in {f.code for f in package(built).findings}
    monkeypatch.setattr(ferrule.grid.page, "_PASSES", 1)
    (error,) = [f for f in package(built).findings if f.level == "error"]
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
    two = "with PANEL: T1, T2 = (Strip(t, [Terminals(1)]) for t in ('T1', 'T2'))\n"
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
