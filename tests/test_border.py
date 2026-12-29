"""What the border prints and what a reference names, as `Style.border` says.

Each option of the border puts zones, line numbers or both on the page, and
places every part in the same place. Only the border and the text of the
references change. `named()` of tests/test_xref.py reads each reference
against the place of its target, and the oracle reads the printed line
numbers, with no code of the pages.
"""

from __future__ import annotations

import re
from dataclasses import fields, is_dataclass, replace
from pathlib import Path
from typing import get_args

import oracle
import pytest
from page_drawings import HORN, block, panel
from test_build import TUMBLER
from test_xref import named
from ways import sized

import ferrule
from ferrule import xref
from ferrule.built import BuiltProject
from ferrule.flow import LEVEL, UPRIGHT
from ferrule.frame import EVERY, Frame, border
from ferrule.grid.layers import AtList
from ferrule.grid.page import Package, draw, package
from ferrule.scene import Group, Line, Scene, Text
from ferrule.style import PRESETS, STYLE, Border, Style

PUMP = Path(__file__).parent.parent / "examples" / "pump" / "pump.py"

OPTIONS: tuple[Border, ...] = get_args(Border)


def styled(border: Border) -> Style:
    return replace(STYLE, border=border)


@pytest.fixture(scope="module")
def built() -> dict[str, BuiltProject]:
    return {path.stem: ferrule.build(ferrule.record(path)) for path in (TUMBLER, PUMP)}


def blank(value: object, style: Style) -> object:
    """Return *value* with the text of every reference in *style* replaced, to compare places alone."""
    if isinstance(value, str):
        return oracle.cite_form(style).sub("(ref)", value)
    if is_dataclass(value) and not isinstance(value, type):
        return tuple((f.name, blank(getattr(value, f.name), style)) for f in fields(value))
    if isinstance(value, (tuple, list)):
        return tuple(blank(v, style) for v in value)
    if isinstance(value, frozenset):
        return frozenset(blank(v, style) for v in value)
    if isinstance(value, dict):
        return tuple((blank(k, style), blank(v, style)) for k, v in value.items())
    return value


def scenes(built: BuiltProject, found: Package, style: Style) -> dict[str, Scene]:
    return {page.label: draw(built, page) for page in found.pages}


def places(built: BuiltProject, style: Style) -> object:
    """Return where the pages of *built* place each symbol and each figure, with no reference text."""
    return blank(
        tuple(
            (page.label, tuple(g.box for g in page.placed.glyphs), page.figures)
            for page in package(built, style).pages
        ),
        style,
    )


def border_texts(scene: Scene) -> list[Text]:
    border = next(i for i in scene.items if isinstance(i, Group) and i.classes == ("border",))
    return [s for s in border.items if isinstance(s, Text) and s.role == "zone"]


def test_the_presets_are_these_options() -> None:
    assert OPTIONS == ("both", "zones", "lines", "hundreds")
    assert (PRESETS["us"].border, PRESETS["iec"].border) == ("both", "zones")


@pytest.mark.parametrize(
    ("border", "zones", "number"),
    [
        ("both", True, "10"),
        ("zones", True, None),
        ("lines", False, "10"),
        ("hundreds", False, "210"),
    ],
)
def test_the_border_prints_the_zones_and_the_line_numbers_that_its_name_says(
    built: dict[str, BuiltProject], border: Border, zones: bool, number: str | None
) -> None:
    style = styled(border)
    scene = draw(built["pump"], package(built["pump"], style).page("2"))
    texts = border_texts(scene)
    inner, rows = Frame(style).inner.x, Frame(style).rows.x
    beside = {t.text for t in texts if inner < t.x < rows}
    around = {t.text for t in texts if not inner < t.x < rows}
    every_zone = [*map(str, range(1, style.zone_columns + 1)), *style.zone_rows]
    assert around == (set(every_zone) if zones else set())
    assert (number in beside) if number else not beside


@pytest.mark.parametrize("name", ["tumbler", "pump"])
def test_each_option_places_everything_in_the_same_place(
    built: dict[str, BuiltProject], name: str
) -> None:
    project = built[name]
    found = {option: places(project, styled(option)) for option in OPTIONS}
    zones = found.pop("zones")
    for option, each in found.items():
        assert each == zones, option


@pytest.mark.parametrize("option", OPTIONS)
@pytest.mark.parametrize("name", ["tumbler", "pump"])
def test_every_reference_names_a_place_where_its_target_is_drawn(
    built: dict[str, BuiltProject], name: str, option: Border
) -> None:
    project = built[name]
    style = styled(option)
    found = package(project, style)
    assert [f for f in found.findings if f.level == "error"] == []
    named(project, found, style)
    drawn = scenes(project, found, style)
    assert oracle.line_number_problems(drawn, style) == []
    for page in found.pages:
        assert oracle.outside_frame(drawn[page.label], style) == [], page.label


@pytest.mark.parametrize("border", ["both", "lines", "hundreds"])
def test_a_style_with_upright_pages_takes_no_border_with_line_numbers(border: Border) -> None:
    """The error comes where the style is built, before any page."""
    level = Style(circuits=LEVEL, border=border)
    for build in (
        lambda: Style(circuits=UPRIGHT, border=border),
        lambda: replace(level, circuits=UPRIGHT),
        lambda: replace(PRESETS["iec"], border=border),
    ):
        with pytest.raises(ValueError, match='Write `border = "zones"`'):
            build()


def test_the_direction_is_a_setting_beside_the_symbol_set() -> None:
    """A ladder with IEC symbols is a style too."""
    us, iec = PRESETS["us"], PRESETS["iec"]
    assert (us.circuits, us.symbol_set) == (LEVEL, "ansi")
    assert (iec.circuits, iec.symbol_set) == (UPRIGHT, "iec")
    assert replace(iec, symbol_set="ansi").circuits == UPRIGHT
    assert replace(iec, circuits=LEVEL).symbol_set == "iec"


def test_a_reference_by_line_names_the_sheet_and_the_line() -> None:
    style = styled("both")
    unit = style.grid
    # The frame is 32 points from the top of the page. Line 1 is the first grid line below it, at 36 points.
    assert xref.line_y(1, style) == pytest.approx(5 * unit)
    assert xref.line(5 * unit, style) == 1
    assert xref.line(xref.line_y(37, style), style) == 37
    assert xref.cite(xref.Spot("6", 100, 5 * unit + 6 * unit), style) == "(6-07)"
    # A part cites its first line, not the middle of its box.
    spot = xref.Spot("4.1", 100, 300, line=xref.line_y(12, style))
    assert xref.cite(spot, style) == "(4.1-12)"
    assert xref.cite(spot, styled("zones")) == "(4.1-E-1)"


def test_a_reference_by_hundreds_is_the_page_and_two_digits_of_the_line() -> None:
    style = styled("hundreds")

    def cited(sheet: str, line: int) -> str:
        return xref.cite(xref.Spot(sheet, 100, xref.line_y(line, style)), style)

    assert (cited("4", 7), cited("4", 42), cited("12", 7)) == ("(407)", "(442)", "(1207)")
    # A page that a sheet runs over to has its own number, so its lines have their own too.
    assert (cited("4.1", 7), cited("4.10", 7)) == ("(4.107)", "(4.1007)")
    # Three digits would make line 107 of sheet 4 read as line 07 of sheet 41.
    assert (cited("41", 7), cited("4", 107)) == ("(4107)", "(4-107)")
    pages = ["1", "4", "4.1", "4.2", "4.10", "4.11", "10", "11", "40", "41", "410", "411"]
    numbers = [xref.line_number(page, n, style) for page in pages for n in range(1, 250)]
    assert len(set(numbers)) == len(numbers)


def test_a_normal_page_has_fewer_than_a_hundred_lines() -> None:
    assert Frame(styled("hundreds")).span == (2, 93)


def over(tmp_path: Path, sheet: int) -> BuiltProject:
    """Return a drawing whose sheet *sheet* runs over to several pages."""
    path = tmp_path / "panel.py"
    text = panel(block(1, 80), HORN).replace('Sheet("One")', f'Sheet("One", number={sheet})')
    path.write_text(text, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


@pytest.mark.parametrize("sheet", [2, 12, 100, 1000])
def test_the_line_numbers_by_hundreds_of_a_sheet_with_several_pages(
    tmp_path: Path, sheet: int
) -> None:
    project = over(tmp_path, sheet)
    style = styled("hundreds")
    found = package(project, style)
    labels = [page.label for page in found.pages if page.number == sheet]
    assert labels[:3] == [f"{sheet}", f"{sheet}.1", f"{sheet}.2"]
    drawn = scenes(project, found, style)
    assert oracle.line_number_problems(drawn, style) == []
    printed = [t.text for page in found.pages for t in border_texts(drawn[page.label])]
    assert f"{sheet}10" in printed and f"{sheet}.110" in printed
    assert len(set(printed)) == len(printed)


def test_a_line_whose_number_reaches_its_tick_has_no_tick() -> None:
    style = styled("hundreds")
    span = Frame(style).span
    for label, ticks in (("2", 92), ("12.1", 92), ("100.10", 92 - 18)):
        shapes = border("P", "T", label, False, [], span, style)
        level = [s for s in shapes if isinstance(s, Line) and s.y1 == s.y2 and s.role == "grid"]
        assert len(level) == ticks, label
        assert sum(isinstance(s, Text) and s.role == "zone" for s in shapes) == 18


@pytest.mark.parametrize("option", ["both", "lines", "hundreds"])
def test_a_line_past_99_has_its_number_in_the_margin(tmp_path: Path, option: Border) -> None:
    project = over(tmp_path, 4)
    style = sized(styled(option), height=1600)
    found = package(project, style)
    assert any(line > 99 for line in found.page("4").lines)
    drawn = scenes(project, found, style)
    assert oracle.line_number_problems(drawn, style) == []
    # The oracle finds such a line when the margin doesn't number it.
    drawn["4"] = draw(project, replace(found.page("4"), lines=frozenset()))
    missing = [p for p in oracle.line_number_problems(drawn, style) if "not numbered" in p]
    assert any(int(p.split()[1]) > 99 for p in missing)


def test_tumbler_cites_these_lines_in_the_us_preset(built: dict[str, BuiltProject]) -> None:
    style = PRESETS["us"]
    found = package(built["tumbler"], style)
    page = found.page("7").placed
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
    # The grid draws the contacts on line 21 of sheet 2 and line 42 of sheet 4. A change that
    # moves them fails here first. The PDF cites zones, not lines, so it gives no literal here.
    assert lines == ["(2-21)", "(4-42)"]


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
    every = EVERY
    first, last = Frame(style).span
    for page in found.pages:
        named = cited[page.label]
        assert set(page.lines) == named, page.label
        texts = border_texts(drawn[page.label])
        numbers = {int(t.text) for t in texts if t.x == column}
        # The zones print on all four edges.
        assert {t.text for t in texts if t.x != column} >= {"A", "K", "1", "14"}
        if page.tables:
            # The page has only tables of strips or cables, and no reference names a line of it.
            assert page.label in ("3.1", "10")
            assert (named, numbers) == (set(), set())
            continue
        # Every fifth line prints too, unless a line beside it prints its number.
        counted = {
            n for n in range(first, last + 1) if n % every == 0 and not {n - 1, n + 1} & named
        }
        assert numbers == named | counted, page.label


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


def test_the_oracle_finds_a_page_of_rows_with_no_column_of_line_numbers(
    built: dict[str, BuiltProject],
) -> None:
    style = PRESETS["us"]
    project = built["tumbler"]
    found = package(project, style)
    drawn = scenes(project, found, style)
    # No reference names a line of sheet 5, so only the missing column is wrong.
    page = replace(found.page("5"), lines=frozenset())
    bare = Group(("border",), tuple(border("P", "T", "5", False, [], None, style)))
    rows = [i for i in draw(project, page).items if not is_border(i)]
    drawn["5"] = replace(drawn["5"], items=(bare, *rows))
    problems = oracle.line_number_problems(drawn, style)
    assert "sheet 5 has no column of line numbers" in problems


def is_border(item: object) -> bool:
    return isinstance(item, Group) and item.classes == ("border",)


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
    found = {places(project, styled(border)) for border in OPTIONS}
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
