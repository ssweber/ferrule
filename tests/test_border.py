"""What the border prints and what a reference names, as `Style.border` says.

Four options are values of the same settings, and one renderer draws each:
zones only, line numbers in the band, zones with line numbers beside the
rail, and lettered columns with the line numbers as the rows. Each option
places every part in the same place. Only the border and the text of the
references change. `named()` of tests/test_xref.py reads each reference
against the place of its target, and the oracle reads the printed line
numbers, with no code of the pages.
"""

from __future__ import annotations

import re
from dataclasses import fields, is_dataclass, replace
from pathlib import Path

import oracle
import pytest
from test_build import TUMBLER
from test_xref import named
from ways import STYLES

import ferrule
from ferrule import xref
from ferrule.built import BuiltProject
from ferrule.flow import LEVEL, UPRIGHT
from ferrule.frame import Frame
from ferrule.grid.layers import AtList
from ferrule.grid.page import Package, draw, package
from ferrule.scene import Group, Line, Scene, Text
from ferrule.style import IEC, PRESETS, STYLE, US, Border, Style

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


def scenes(built: BuiltProject, found: Package, style: Style) -> dict[str, Scene]:
    return {page.label: draw(built, page) for page in found.pages}


def places(built: BuiltProject, style: Style) -> object:
    """Return where the pages of *built* place each symbol and each figure, with no reference text."""
    return blank(
        tuple(
            (page.label, tuple(g.box for g in page.placed.glyphs), page.figures)
            for page in package(built, style).pages
        )
    )


def border_texts(scene: Scene) -> list[Text]:
    border = next(i for i in scene.items if isinstance(i, Group) and i.classes == ("border",))
    return [s for s in border.items if isinstance(s, Text) and s.role == "zone"]


def test_the_presets_are_these_options() -> None:
    assert PRESETS["iec"].border == IEC == OPTIONS["zones"]
    assert PRESETS["us"].border == US == OPTIONS["zones and lines"]


@pytest.mark.parametrize("name", ["tumbler", "pump"])
def test_each_option_places_everything_in_the_same_place(
    built: dict[str, BuiltProject], name: str
) -> None:
    project = built[name]
    found = {option: places(project, styled(border)) for option, border in OPTIONS.items()}
    zones = found.pop("zones")
    for option, each in found.items():
        assert each == zones, option


@pytest.mark.parametrize("option", OPTIONS)
@pytest.mark.parametrize("name", ["tumbler", "pump"])
def test_every_reference_names_a_place_where_its_target_is_drawn(
    built: dict[str, BuiltProject], name: str, option: str
) -> None:
    project = built[name]
    style = styled(OPTIONS[option])
    found = package(project, style)
    assert [f for f in found.findings if f.level == "error"] == []
    named(project, found, style)
    drawn = scenes(project, found, style)
    assert oracle.line_number_problems(drawn, style) == []
    for page in found.pages:
        assert oracle.outside_frame(drawn[page.label], style) == [], page.label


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
    found = package(project, style)
    warned = [f for f in found.findings if f.code.startswith("border-")]
    assert [(f.code, f.level) for f in warned] == [(code, "warning")]
    assert warned[0].hint
    for page in found.pages:
        assert draw(project, page).items


@pytest.mark.parametrize(
    "border",
    [Border(cites="line"), Border(rows="lines"), Border(rail_lines=True), US],
    ids=["cites lines", "rows by line", "lines at the rail", "us"],
)
def test_a_style_with_upright_pages_takes_no_border_with_line_numbers(border: Border) -> None:
    """The error comes where the style is built, before any page."""
    level = Style(direction=LEVEL, border=border)
    for build in (
        lambda: Style(direction=UPRIGHT, border=border),
        lambda: replace(level, direction=UPRIGHT),
        lambda: replace(PRESETS["iec"], border=border),
    ):
        with pytest.raises(ValueError, match='Set `border.cites` to "zone"'):
            build()


def test_the_direction_is_a_setting_beside_the_symbol_set() -> None:
    """A ladder with IEC symbols is a style too."""
    us, iec = PRESETS["us"], PRESETS["iec"]
    assert (us.direction, us.symbol_set) == (LEVEL, "ansi")
    assert (iec.direction, iec.symbol_set) == (UPRIGHT, "iec")
    assert replace(iec, symbol_set="ansi").direction == UPRIGHT
    assert replace(iec, direction=LEVEL).symbol_set == "iec"


@pytest.mark.parametrize("name", sorted(STYLES))
def test_no_preset_warns_about_its_border(built: dict[str, BuiltProject], name: str) -> None:
    found = package(built["pump"], STYLES[name])
    assert not [f for f in found.findings if f.code.startswith("border-")]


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
        if isinstance(entry.at, AtList) and entry.text:
            glyph = page.grid.glyphs[entry.at.glyph]
            refs.setdefault(f"{glyph.text}.{glyph.part}", []).append(entry.text)
    # The list of C1's coil names its contacts on the overload sheet and the PLC sheet, by the
    # first line of each, where the pages draw them.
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
    # Each of the three main poles has a line, and the poles stand on one line of sheet 2.
    assert refs["C1.coil"] == [lines[0]] * 3 + lines[1:]
    # The grid draws the contacts on line 9 of sheet 2 and line 44 of sheet 4. A change that
    # moves them fails here first. The PDF cites zones, not lines, so it gives no literal here.
    assert lines == ["(2-09)", "(4-44)"]


def test_the_border_numbers_the_lines_that_references_name(built: dict[str, BuiltProject]) -> None:
    style = PRESETS["us"]
    project = built["tumbler"]
    found = package(project, style)
    drawn = scenes(project, found, style)
    # The lines of each page that the references of every page name, read from their text.
    cited: dict[str, set[int]] = {page.label: set() for page in found.pages}
    for scene in drawn.values():
        for shape in oracle._flat(scene.items):
            if isinstance(shape, Text):
                for sheet, row, number in oracle.cites(shape.text):
                    assert not row
                    cited[sheet].add(number)
    assert cited["4"]
    column = style.margin + style.zone_band + style.zone_band / 2
    every = style.border.line_every
    first, last = Frame(style).span
    for page in found.pages:
        named = cited[page.label]
        assert set(page.lines) == named, page.label
        texts = border_texts(drawn[page.label])
        numbers = {int(t.text) for t in texts if t.x == column}
        # Every fifth line prints too, unless a line beside it prints its number.
        counted = {
            n for n in range(first, last + 1) if n % every == 0 and not {n - 1, n + 1} & named
        }
        assert numbers == named | counted, page.label
        # The zones still print on all four edges.
        assert {t.text for t in texts if t.x != column} >= {"A", "K", "1", "14"}


def test_the_oracle_finds_a_named_line_that_the_border_does_not_number(
    built: dict[str, BuiltProject],
) -> None:
    style = PRESETS["us"]
    project = built["tumbler"]
    found = package(project, style)
    drawn = scenes(project, found, style)
    drawn["4"] = draw(project, replace(found.page("4"), lines=frozenset()))
    problems = oracle.line_number_problems(drawn, style)
    assert any("of sheet 4 is named and not numbered" in f for f in problems)


def test_lines_as_rows_print_lettered_columns_and_numbered_bands(
    built: dict[str, BuiltProject],
) -> None:
    style = styled(OPTIONS["lines as rows"])
    project = built["tumbler"]
    page = package(project, style).page("6")
    scene = draw(project, page)
    top = style.margin + style.zone_band / 2
    left = style.margin + style.zone_band / 2
    texts = border_texts(scene)
    columns = [t.text for t in texts if t.y < top + style.zone_band / 2]
    assert columns == [chr(ord("A") + i) for i in range(style.zone_columns)]
    rows = {t.text for t in texts if t.x == left}
    assert page.lines
    assert {f"{n:02d}" for n in page.lines} <= rows
    assert all(re.fullmatch(r"\d\d", text) for text in rows)
    border = next(i for i in scene.items if isinstance(i, Group) and i.classes == ("border",))
    ticks = [s for s in border.items if isinstance(s, Line) and s.y1 == s.y2 and s.x2 - s.x1 != 0]
    assert ticks


STARTS_AT_A_PIN = """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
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
    # The block starts at the control's valve output, so the tag "<tag>:2" is centered over
    # a part beside the left rail. A long tag moves the part right in every style.
    path = tmp_path / "panel.py"
    path.write_text(STARTS_AT_A_PIN.format(tag=tag), encoding="utf-8")
    project = ferrule.build(ferrule.record(path))
    found = {places(project, styled(border)) for border in OPTIONS.values()}
    assert len(found) == 1
    style = PRESETS["us"]
    drawn = scenes(project, package(project, style), style)
    assert oracle.line_number_problems(drawn, style) == []
    tags = [
        shape
        for scene in drawn.values()
        for shape in oracle._flat(scene.items)
        if isinstance(shape, Text) and shape.text == f"{tag}:2"
    ]
    assert tags
