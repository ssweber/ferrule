"""What the border prints and what a reference names, as `Style.border` says (decisions #180).

Four options are values of the same settings, and one renderer draws each:
zones only, line numbers in the band, zones with line numbers beside the
rail, and lettered columns with the line numbers as the rows. Each option
places every part in the same place. Only the border and the text of the
references change. The oracle reads each reference against the printed
line numbers or zones, with no layout code (decisions #167).
"""

from __future__ import annotations

import re
from dataclasses import fields, is_dataclass, replace
from pathlib import Path

import oracle
import pytest
from test_build import TUMBLER

import ferrule
from ferrule import xref
from ferrule.built import BuiltProject
from ferrule.grid.layers import AtSlot
from ferrule.grid.page import package
from ferrule.ladder import draw_sheet
from ferrule.layout import Placements, layout, line_span
from ferrule.scene import Group, Line, Scene, Text
from ferrule.style import IEC, PRESETS, STYLE, US, Border, Style, Texts
from ferrule.svg import svg

PUMP = Path(__file__).parent.parent / "examples" / "pump" / "pump.py"

OPTIONS = {
    "zones": Border(),
    "lines": Border(columns=None, rows="lines", cites="line"),
    "zones and lines": Border(rail_lines=True, cites="line"),
    "lines as rows": Border(columns="letters", rows="lines", cites="line"),
}


def styled(border: Border) -> Style:
    return replace(STYLE, border=border)


@pytest.fixture(scope="module")
def built() -> dict[str, BuiltProject]:
    return {path.stem: ferrule.build(ferrule.record(path)) for path in (TUMBLER, PUMP)}


def blank(value: object) -> object:
    """Return *value* with the text of every reference replaced, to compare places alone."""
    if isinstance(value, str):
        return oracle.CITE.sub("(ref)", value)
    if is_dataclass(value) and not isinstance(value, type):
        return tuple((f.name, blank(getattr(value, f.name))) for f in fields(value))
    if isinstance(value, (tuple, list)):
        return tuple(blank(v) for v in value)
    if isinstance(value, frozenset):
        return frozenset(blank(v) for v in value)
    if isinstance(value, dict):
        return tuple((blank(k), blank(v)) for k, v in value.items())
    return value


def scenes(built: BuiltProject, placements: Placements, style: Style) -> dict[str, Scene]:
    return {plan.label: draw_sheet(built, plan, style) for plan in placements.sheets}


def border_texts(scene: Scene) -> list[Text]:
    border = next(i for i in scene.items if isinstance(i, Group) and i.classes == ("border",))
    return [s for s in border.items if isinstance(s, Text) and s.role == "zone"]


def test_the_presets_are_these_options() -> None:
    assert PRESETS["iec"].border == IEC == OPTIONS["zones"]
    assert PRESETS["us"].border == US == OPTIONS["zones and lines"]


EVERY_TEXTS = [
    Texts(upright_numbers, upright_pins, terminals)
    for upright_numbers in ("turned", "level")
    for upright_pins in ("left", "right")
    for terminals in ("joined", "split")
]
"""Every value of `Style.texts`."""


@pytest.mark.parametrize("preset", sorted(PRESETS))
@pytest.mark.parametrize("name", ["tumbler", "pump"])
def test_the_layout_draws_the_same_pages_for_every_text_setting(
    built: dict[str, BuiltProject], name: str, preset: str
) -> None:
    """Only the grid reads `Style.texts` (decisions #183)."""
    assert len(set(EVERY_TEXTS)) == 8 and PRESETS["iec"].texts != Texts()
    project = built[name]

    def pages(style: Style) -> dict[str, str]:
        placements = layout(project, style)
        return {label: svg(scene) for label, scene in scenes(project, placements, style).items()}

    usual = pages(replace(PRESETS[preset], texts=Texts()))
    assert len(usual) >= len(project.sheets)
    for texts in EVERY_TEXTS:
        assert pages(replace(PRESETS[preset], texts=texts)) == usual, texts


@pytest.mark.parametrize("name", ["tumbler", "pump"])
def test_each_option_places_everything_in_the_same_place(
    built: dict[str, BuiltProject], name: str
) -> None:
    project = built[name]
    places = {
        option: blank(layout(project, styled(border)).sheets) for option, border in OPTIONS.items()
    }
    zones = places.pop("zones")
    for option, found in places.items():
        assert found == zones, option


@pytest.mark.parametrize("option", OPTIONS)
@pytest.mark.parametrize("name", ["tumbler", "pump"])
def test_every_reference_names_a_place_where_its_target_is_drawn(
    built: dict[str, BuiltProject], name: str, option: str
) -> None:
    project = built[name]
    style = styled(OPTIONS[option])
    placements = layout(project, style)
    assert placements.findings == ()
    drawn = scenes(project, placements, style)
    assert oracle.reference_problems(project, placements, style) == []
    assert oracle.break_problems(project, placements, style) == []
    assert oracle.figure_problems(project, placements, style, scenes=drawn) == []
    assert oracle.line_number_problems(drawn, style) == []
    for plan in placements.sheets:
        assert oracle.outside_frame(drawn[plan.label], style) == [], plan.label


def test_a_reference_by_line_names_the_sheet_and_the_line() -> None:
    style = styled(US)
    unit = style.grid
    # The frame is 32 points from the top of the page. Line 1 is the first grid line below it, at 36 points.
    assert xref.line_y(1, style) == pytest.approx(5 * unit)
    assert xref.line(5 * unit, style) == 1
    assert xref.line(xref.line_y(37, style), style) == 37
    assert xref.cite(xref.Spot("6", 100, 5 * unit + 6 * unit), style) == "(6-07)"
    # A part cites its first line, not the middle of its box.
    spot = xref.Spot("4.1", 100, 300, line=xref.line_y(12, style))
    assert xref.cite(spot, style) == "(4.1-12)"
    assert xref.cite(spot, styled(IEC)) == "(4.1-E-1)"


def test_tumbler_cites_these_lines_in_the_us_preset(built: dict[str, BuiltProject]) -> None:
    style = PRESETS["us"]
    found = package(built["tumbler"], style)
    page = found.page("6").placed
    refs: dict[str, list[str]] = {}
    for put in page.puts:
        entry = page.entries[put.entry]
        if entry.layer == "references" and isinstance(entry.at, AtSlot):
            glyph = page.grid.glyphs[entry.at.glyph]
            refs.setdefault(f"{glyph.text}.{glyph.part}", []).append(entry.text)
    # C1's coil names its contacts on the overload sheet and the PLC sheet, by the first line
    # of each, where the pages draw them.
    assert all(re.fullmatch(r"\(\d-\d\d\)", text) for texts in refs.values() for text in texts)
    (c1,) = [d for d in built["tumbler"].devices if d.tag == "C1"]
    lines = []
    for part in c1.moves["coil"]:
        for other in found.pages:
            for glyph in other.placed.grid.glyphs:
                if (glyph.device, glyph.part) == ("C1", part):
                    _, y = other.placed.middle(glyph.track, glyph.column)
                    lines.append(xref.cite(xref.Spot(other.label, 0.0, 0.0, line=y), style))
    assert [line.split("-")[0] for line in lines] == ["(2", "(4"]
    assert refs["C1.coil"] == lines
    # The grid draws the contacts on line 8 of sheet 2 and line 42 of sheet 4. A change that
    # moves them fails here first. The PDF cites zones, not lines, so it gives no literal here.
    assert lines == ["(2-08)", "(4-42)"]


def test_the_border_numbers_the_lines_that_references_name(built: dict[str, BuiltProject]) -> None:
    style = PRESETS["us"]
    project = built["tumbler"]
    placements = layout(project, style)
    drawn = scenes(project, placements, style)
    # The lines of each page that the references of every page name, read from their text.
    cited: dict[str, set[int]] = {plan.label: set() for plan in placements.sheets}
    for scene in drawn.values():
        for shape in oracle._flat(scene.items):
            if isinstance(shape, Text):
                for sheet, row, number in oracle.cites(shape.text):
                    assert not row
                    cited[sheet].add(number)
    assert cited["4"]
    column = style.margin + style.zone_band + style.zone_band / 2
    every = style.border.line_every
    first, last = line_span(style)
    for plan in placements.sheets:
        named = cited[plan.label]
        assert set(plan.lines) == named, plan.label
        texts = border_texts(drawn[plan.label])
        numbers = {int(t.text) for t in texts if t.x == column}
        # Every fifth line prints too, unless a line beside it prints its number.
        counted = {
            n for n in range(first, last + 1) if n % every == 0 and not {n - 1, n + 1} & named
        }
        assert numbers == named | counted, plan.label
        # The zones still print on all four edges.
        assert {t.text for t in texts if t.x != column} >= {"A", "K", "1", "14"}


def test_the_oracle_finds_a_named_line_that_the_border_does_not_number(
    built: dict[str, BuiltProject],
) -> None:
    style = PRESETS["us"]
    project = built["tumbler"]
    placements = layout(project, style)
    drawn = scenes(project, placements, style)
    plan = placements.sheet(4)
    drawn["4"] = draw_sheet(project, replace(plan, lines=frozenset()), style)
    found = oracle.line_number_problems(drawn, style)
    assert any("of sheet 4 is named and not numbered" in f for f in found)


def test_lines_as_rows_print_lettered_columns_and_numbered_bands(
    built: dict[str, BuiltProject],
) -> None:
    style = styled(OPTIONS["lines as rows"])
    project = built["tumbler"]
    plan = layout(project, style).sheet(6)
    scene = draw_sheet(project, plan, style)
    top = style.margin + style.zone_band / 2
    left = style.margin + style.zone_band / 2
    texts = border_texts(scene)
    columns = [t.text for t in texts if t.y < top + style.zone_band / 2]
    assert columns == [chr(ord("A") + i) for i in range(style.zone_columns)]
    rows = {t.text for t in texts if t.x == left}
    assert {f"{n:02d}" for n in plan.lines} <= rows
    assert all(re.fullmatch(r"\d\d", text) for text in rows)
    border = next(i for i in scene.items if isinstance(i, Group) and i.classes == ("border",))
    ticks = [s for s in border.items if isinstance(s, Line) and s.y1 == s.y2 and s.x2 - s.x1 != 0]
    assert ticks


@pytest.mark.parametrize(
    ("border", "code"),
    [
        (Border(cites="line"), "border-without-lines"),
        (Border(rows="lines"), "border-without-zones"),
        (Border(columns=None), "border-without-zones"),
        (Border(rows="lines", rail_lines=True, cites="line"), "border-lines-twice"),
        (Border(line_every=0), "border-line-every"),
    ],
)
def test_a_border_that_cannot_be_followed_is_a_warning_and_still_draws(
    built: dict[str, BuiltProject], border: Border, code: str
) -> None:
    project = built["pump"]
    style = styled(border)
    placements = layout(project, style)
    assert [(f.code, f.level) for f in placements.findings] == [(code, "warning")]
    assert placements.findings[0].hint
    for plan in placements.sheets:
        assert draw_sheet(project, plan, style).items


STARTS_AT_A_PIN = """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail("P"), Rail("N1")
with Location("Main"):
    {tag} = IgnitionControl("{tag}")
    SV1 = GasValve("SV1")
with Sheet("S"):
    with power(P, ret=N1): load({tag}.call)
    with power({tag}.valve("8"), ret=N1): load(SV1)
"""


@pytest.mark.parametrize("tag", ["R3", "IGNCTRL12", "IGNITIONCONTROL1"])
def test_the_tag_of_a_part_that_starts_a_block_stays_clear_of_the_line_numbers(
    tmp_path: Path, tag: str
) -> None:
    # The block starts at the control's valve output, so the tag "<tag>:2" is centred over
    # a part beside the left rail. A long tag moves the part right in every style.
    path = tmp_path / "panel.py"
    path.write_text(STARTS_AT_A_PIN.format(tag=tag), encoding="utf-8")
    project = ferrule.build(ferrule.record(path))
    places = {
        name: blank(layout(project, styled(border)).sheets) for name, border in OPTIONS.items()
    }
    assert len(set(places.values())) == 1
    style = PRESETS["us"]
    placements = layout(project, style)
    drawn = scenes(project, placements, style)
    assert oracle.line_number_problems(drawn, style) == []
    tags = [
        shape
        for scene in drawn.values()
        for shape in oracle._flat(scene.items)
        if isinstance(shape, Text) and shape.text == f"{tag}:2"
    ]
    assert tags
