"""The cover of a package: its name, its fields and the table of its sheets (`ferrule.cover`)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from functools import cache
from io import BytesIO
from itertools import combinations
from pathlib import Path

import pytest
from pypdf import PdfReader

import ferrule
from ferrule.cli import main
from ferrule.cover import Cover, covers
from ferrule.fonts import box, printed
from ferrule.frame import Frame
from ferrule.grid.page import Package, Page, draw, package
from ferrule.scene import Box, Group, Line, Rect, Scene, Text, struck
from ferrule.style import PAPERS, PRESETS, STYLE, Style
from ferrule.svg import svg

EXAMPLES = Path(__file__).parent.parent / "examples"

PANEL = """\
from ferrule import *
from ferrule.hardware.generic import *
{project}
DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
with Location("Main"):
    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")
    LS1 = LimitSwitch("LS1")
with Sheet("Controls"):
    with power(DC_24V):
        with wire(LS1.no): load(R1)
"""

FIELDS = (
    'Project("Line 3", description="Main panel", company="Smith Controls", customer="Acme Foods",'
    ' job="1042", drawing="E-100", drawn_by="J. Smith", date="2026-12-17", checked_by="R. Jones")'
)

# Each paper, each way that it lies, in each preset.
WAYS: dict[str, Style] = {
    f"{preset} {paper} {layout}": replace(PRESETS[preset], sheet_size=size, sheet_layout=layout)
    for preset in ("us", "iec")
    for paper, size in PAPERS.items()
    for layout in ("landscape", "portrait")
}


def saved(folder: Path, project: str) -> Path:
    path = folder / "panel.py"
    path.write_text(PANEL.format(project=project), encoding="utf-8")
    return path


def built_from(folder: Path, project: str) -> ferrule.BuiltProject:
    return ferrule.build(ferrule.record(saved(folder, project)))


@cache
def example(name: str) -> ferrule.BuiltProject:
    return ferrule.build(ferrule.record(EXAMPLES / name / f"{name}.py"))


def numbered(found: Package, pages: Sequence[tuple[str, str]]) -> Package:
    """Return *found* with a page for each number and title of *pages*."""

    def page(label: str, title: str) -> Page:
        first = found.pages[0]
        grid = replace(first.placed.grid, label=label, title=title)
        return replace(first, placed=replace(first.placed, grid=grid))

    return replace(found, pages=tuple(page(*each) for each in pages))


def group(scene: Scene, name: str) -> Group:
    (found,) = (i for i in scene.items if isinstance(i, Group) and i.classes == (name,))
    return found


def texts(cover: Cover) -> list[Text]:
    """Return the texts of *cover*, without those of its border."""
    return [each for each in group(cover.scene, "cover").items if isinstance(each, Text)]


def tables(cover: Cover) -> list[Rect]:
    return [each for each in group(cover.scene, "cover").items if isinstance(each, Rect)]


def inside(outer: Box | Rect, inner: Box) -> bool:
    return (
        outer.x <= inner.x
        and outer.y <= inner.y
        and inner.x + inner.w <= outer.x + outer.w
        and inner.y + inner.h <= outer.y + outer.h
    )


def listed(found: tuple[Cover, ...]) -> list[tuple[str, str]]:
    """Read the table back from the drawings of *found*: the number and the title of each line, in order."""
    lines: list[tuple[str, str]] = []
    for cover in found:
        for table in tables(cover):
            (middle,) = (
                each.x1
                for each in group(cover.scene, "cover").items
                if isinstance(each, Line)
                and each.x1 == each.x2
                and table.x < each.x1 < table.x + table.w
            )
            held = [t for t in texts(cover) if inside(table, box(t))]
            starts = [t for t in held if t.x < middle]
            assert [t.text for t in held if t.role == "caption"] == ["SHEET", "TITLE"]
            for n, start in enumerate(starts):
                end = starts[n + 1].y if n + 1 < len(starts) else table.y + table.h
                title = [t.text for t in held if t.x > middle and start.y <= t.y < end]
                if start.role != "caption":
                    lines.append((start.text, " ".join(title)))
    return lines


def faults(cover: Cover, style: Style) -> list[str]:
    """Return each text of *cover* that leaves its room, touches another text or stands on a line."""
    frame = Frame(style)
    room = replace(frame.inner, h=frame.inner.h - frame.title.h)
    boxes = [(each.text, box(each, style)) for each in texts(cover) if printed(each.text)]
    lines = [each for each in group(cover.scene, "cover").items if not isinstance(each, Text)]
    found = [f"{text} leaves the page" for text, each in boxes if not inside(room, each)]
    found += [f"{text} stands on a line" for text, each in boxes if struck(lines, each)]
    found += [
        f"{a} stands on {b}"
        for (a, p), (b, q) in combinations(boxes, 2)
        if p.x < q.x + q.w and q.x < p.x + p.w and p.y < q.y + q.h and q.y < p.y + p.h
    ]
    return found


@pytest.mark.parametrize("preset", ["us", "iec"])
@pytest.mark.parametrize("name", ["pump", "tumbler"])
def test_the_cover_of_an_example_lists_each_page(name: str, preset: str) -> None:
    style = PRESETS[preset]
    found = package(example(name), style)
    drawn = covers(example(name), found, style)
    assert [cover.label for cover in drawn] == ["1"]
    assert faults(drawn[0], style) == []
    assert texts(drawn[0])[0].text == name.capitalize()
    assert listed(drawn) == [("1", "Cover"), *((page.label, page.title) for page in found.pages)]
    band = [t.text for t in group(drawn[0].scene, "border").items if isinstance(t, Text)]
    # No lock has the numbers of the example, so the title band ends in DRAFT.
    assert band.pop() == "DRAFT"
    cells = dict(zip(band[-2::-2], band[::-2], strict=False))
    assert (cells["PROJECT"], cells["TITLE"]) == (name.capitalize(), "Cover")
    assert cells["SHEET"] == "Sheet 1"


@pytest.mark.parametrize("count", [0, 1, 9, 60, 200])
@pytest.mark.parametrize("way", WAYS)
def test_a_table_of_any_length_has_room_on_each_paper(tmp_path: Path, way: str, count: int) -> None:
    style = WAYS[way]
    built = built_from(tmp_path, FIELDS)
    pages = [(str(n), f"Motor feeders {n}") for n in range(2, count + 2)]
    drawn = covers(built, numbered(package(built), pages), style)
    assert [fault for cover in drawn for fault in faults(cover, style)] == []
    own = [("1", "Cover"), *((f"1.{n}", "Cover (continued)") for n in range(1, len(drawn)))]
    assert [(cover.label, cover.title) for cover in drawn] == own
    assert listed(drawn) == [*own, *pages]
    # A page goes on only after two columns, and the second column starts only after a full one.
    assert [len(tables(cover)) for cover in drawn[:-1]] == [2] * (len(drawn) - 1)
    assert len(drawn) == 1 or count > 9
    if count <= 9:
        assert len(tables(drawn[0])) == 1


def test_a_page_that_goes_on_is_a_line_of_the_table(tmp_path: Path) -> None:
    built = built_from(tmp_path, 'Project("Line 3")')
    pages = [("4", "PLC"), ("4.1", "PLC (continued)"), ("5", "")]
    assert listed(covers(built, numbered(package(built), pages))) == [("1", "Cover"), *pages]


@pytest.mark.parametrize("way", WAYS)
def test_a_long_text_goes_on_to_another_line_and_loses_nothing(tmp_path: Path, way: str) -> None:
    style = WAYS[way]
    name = " ".join(["Automatic parts washer with a dryer and a conveyor"] * 3)
    word = "E-100/" * 60
    title = " ".join(["The feeders of the conveyors, the lifts and the brakes"] * 6)
    built = built_from(tmp_path, f'Project("{name}", description="{name}", drawing="{word}")')
    pages = [(str(n), title) for n in range(2, 62)]
    drawn = covers(built, numbered(package(built), pages), style)
    assert [fault for cover in drawn for fault in faults(cover, style)] == []
    assert " ".join(t.text for t in texts(drawn[0]) if t.role == "package") == name
    assert " ".join(t.text for t in texts(drawn[0]) if t.role == "title") == name
    head = [t.text for t in texts(drawn[0]) if t.role == "note" and t.y < tables(drawn[0])[0].y]
    assert "".join(head) == word
    assert listed(drawn)[-60:] == pages


def test_the_cover_prints_each_stated_field_once_and_leaves_no_gap(tmp_path: Path) -> None:
    def head(project: str) -> list[Text]:
        built = built_from(tmp_path, project)
        (cover,) = covers(built, package(built))
        return [t for t in texts(cover) if t.y < tables(cover)[0].y]

    assert [t.text for t in head(FIELDS)] == [
        *("Line 3", "Main panel", "COMPANY", "Smith Controls", "CUSTOMER", "Acme Foods"),
        *("JOB NO.", "1042", "DRAWING NO.", "E-100", "DRAWN BY", "J. Smith"),
        *("DATE", "2026-12-17", "CHECKED BY", "R. Jones"),
    ]
    assert [t.text for t in head('Project("Line 3")')] == ["Line 3"]
    # The date stands where the company stands on a cover that states the company alone.
    [_, _, date] = head('Project("Line 3", date="2026")')
    [_, _, company] = head('Project("Line 3", company="Smith")')
    assert (date.text, company.text, date.y) == ("2026", "Smith", company.y)


def test_the_company_and_the_description_change_no_other_page(tmp_path: Path) -> None:
    def pages(project: str) -> list[str]:
        built = built_from(tmp_path, project)
        found = package(built)
        assert built.findings == []
        return [svg(draw(built, page)) for page in found.pages]

    more = 'Project("Line 3", job="1", company="Smith Controls", description="Main panel")'
    assert pages(more) == pages('Project("Line 3", job="1")')


def test_only_the_cover_has_a_rule_for_the_size_of_the_name(tmp_path: Path) -> None:
    built = built_from(tmp_path, 'Project("Line 3")')
    found = package(built)
    (cover,) = covers(built, found)
    assert "text.package{font-size:24px;font-weight:bold}" in svg(cover.scene)
    assert "package" not in svg(draw(built, found.pages[0]))


def test_the_border_of_the_cover_has_the_zones_and_no_line_numbers(tmp_path: Path) -> None:
    built = built_from(tmp_path, 'Project("Line 3")')
    found = package(built)
    (cover,) = covers(built, found)

    def printed_in_the_bands(scene: Scene) -> set[str]:
        items = group(scene, "border").items
        return {t.text for t in items if isinstance(t, Text) and t.role == "zone"}

    zones = {*STYLE.zone_rows, *(str(n + 1) for n in range(STYLE.zone_columns))}
    assert printed_in_the_bands(cover.scene) == zones
    assert printed_in_the_bands(draw(built, found.pages[0])) > zones


def test_build_writes_the_cover_first(tmp_path: Path) -> None:
    path = saved(tmp_path, FIELDS)
    assert main(["build", str(path)]) == 0
    assert sorted(p.name for p in tmp_path.glob("*.svg")) == [
        "panel.page-1.svg",
        "panel.page-2.svg",
    ]
    pdf = PdfReader(BytesIO((tmp_path / "panel.package.pdf").read_bytes()), strict=True)
    assert [mark["/Title"] for mark in pdf.outline if isinstance(mark, dict)] == [
        "1 Cover",
        "2 Controls",
    ]
    assert "Smith Controls" in pdf.pages[0].extract_text()


def test_a_drawing_with_no_project_has_no_cover(tmp_path: Path) -> None:
    path = saved(tmp_path, "")
    built = ferrule.build(ferrule.record(path))
    assert covers(built, package(built)) == ()
    assert main(["build", str(path)]) == 0
    assert [p.name for p in tmp_path.glob("*.svg")] == ["panel.page-2.svg"]


def test_the_cover_of_a_build_with_an_error_says_so(tmp_path: Path) -> None:
    built = built_from(tmp_path, 'Project("Line 3")\nM9 = Motor("M9")')
    found = package(built)
    (cover,) = covers(built, found)
    notes = [each for each in cover.scene.items if isinstance(each, Text)]
    assert [note.text for note in notes] == [found.pages[0].note]
    assert notes[0].text.startswith("NOT CLEAN")


def test_a_character_that_only_the_cover_has_is_a_warning_on_the_project(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def warned(project: str) -> list[str]:
        main(["check", "--concise", str(saved(tmp_path, project))])
        out = capsys.readouterr().out.splitlines()
        return [line.partition("panel.py:")[2] for line in out if "[pdf-character]" in line]

    [line] = warned('Project("Line 3", description="\u6f22 panel")')
    assert line.startswith("3:")
    assert "on page 1, the fonts of the PDF lack \u6f22," in line
    # The title band of each page prints the name, so the cover says nothing more.
    [line] = warned('Project("Line \u6f22")')
    assert "on page 2, the fonts of the PDF lack \u6f22," in line
    # The cover alone prints the description, so it has a warning also for a character of page 2.
    lines = warned('Project("Line \u6f22", description="\u6f22\u5b57")')
    assert len(lines) == 2
    assert any("on page 1, the fonts of the PDF lack \u6f22 \u5b57," in line for line in lines)
