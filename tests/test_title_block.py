"""The title-block keywords of `Project(...)` and the cells that the title band prints for them."""

from __future__ import annotations

from dataclasses import fields, replace
from pathlib import Path

import pytest

import ferrule
from ferrule.frame import TITLE_CAPTIONS, border, title_cells, title_overflow
from ferrule.grid.page import package
from ferrule.project import TitleBlock
from ferrule.scene import Text
from ferrule.style import PAPERS, STYLE

PANEL = """\
from ferrule import *
from ferrule.hardware.generic import *
{project}
DC_24V, DC_0V = Rail.supply("DC_24V", neutral="DC_0V", volts="24vdc")
with Location("Main"):
    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")
    LS1 = LimitSwitch("LS1")
with Sheet("{title}"):
    with power(DC_24V):
        with wire(LS1.no): load(R1)
"""

STATED = (
    'Project("Line 3", customer="Acme Foods", job="1042", drawing="E-100",'
    ' drawn_by="J. Smith", date="2026-12-17", checked_by="")'
)


def built_from(tmp_path: Path, project: str, title: str = "Controls") -> ferrule.BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(PANEL.format(project=project, title=title), encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def band_texts(built: ferrule.BuiltProject) -> list[str]:
    """Return the texts of the title band of the first page, from left to right, captions first."""
    found = package(built)
    page = found.pages[0]
    shapes = border(
        built.project,
        page.placed.grid.title,
        page.label,
        page.continued,
        page.lines,
        (1, 1),
        STYLE,
        built.title_block,
    )
    texts = [s for s in shapes if isinstance(s, Text) and s.role in ("caption", "title")]
    return [t.text for t in sorted(texts, key=lambda t: (t.x, t.y))]


def test_the_build_keeps_each_stated_keyword_in_the_order_of_the_fields(tmp_path: Path) -> None:
    built = built_from(tmp_path, STATED)
    assert built.findings == []
    assert built.title_block == {
        "customer": "Acme Foods",
        "job": "1042",
        "drawing": "E-100",
        "drawn_by": "J. Smith",
        "date": "2026-12-17",
        "checked_by": "",
    }
    # The description and the company print on the cover only.
    band = [f.name for f in fields(TitleBlock) if f.name not in ("description", "company")]
    assert list(TITLE_CAPTIONS) == band


def test_a_project_with_no_title_block_keywords_states_none(tmp_path: Path) -> None:
    assert built_from(tmp_path, 'Project("Line 3")').title_block == {}
    assert built_from(tmp_path, "").title_block == {}


def test_the_title_band_prints_each_stated_field_between_the_title_and_the_sheet(
    tmp_path: Path,
) -> None:
    built = built_from(tmp_path, 'Project("Line 3", job="1042", drawn_by="J. Smith")')
    assert band_texts(built) == [
        "PROJECT",
        "Line 3",
        "TITLE",
        "Controls",
        "JOB NO.",
        "1042",
        "DRAWN BY",
        "J. Smith",
        "SHEET",
        "Sheet 2",
    ]


def test_empty_text_prints_a_cell_with_its_caption_and_nothing_in_it(tmp_path: Path) -> None:
    built = built_from(tmp_path, 'Project("Line 3", checked_by="")')
    assert band_texts(built)[4:6] == ["CHECKED BY", ""]


def test_a_title_band_with_no_fields_has_the_three_cells_of_before(tmp_path: Path) -> None:
    cells = title_cells("Line 3", "Controls", "2", False, {}, STYLE)
    assert [c.caption for c in cells] == ["PROJECT", "TITLE", "SHEET"]
    inner = STYLE.margin + STYLE.zone_band
    split1 = inner + (STYLE.page_width - 2 * inner) * STYLE.title_split
    assert cells[1].x == split1
    assert cells[1].x + cells[1].w == STYLE.page_width - inner - STYLE.title_sheet_width


def test_a_field_cell_is_as_wide_as_its_text_and_the_cells_touch(tmp_path: Path) -> None:
    fields = {"customer": "Acme Foods of the Greater Cincinnati Area", "date": "2026"}
    cells = title_cells("Line 3", "Controls", "2", False, fields, STYLE)
    for left, right in zip(cells, cells[1:], strict=False):
        assert left.x + left.w == pytest.approx(right.x)
    assert title_overflow(cells, STYLE) == []


@pytest.mark.parametrize("keyword", [f.name for f in fields(TitleBlock)])
def test_a_keyword_that_is_not_text_is_a_text_value_error(tmp_path: Path, keyword: str) -> None:
    built = built_from(tmp_path, f'Project("Line 3", {keyword}=1042)')
    [finding] = [f for f in built.findings if f.code == "text-value"]
    assert finding.level == "error"
    assert finding.where.line == 3
    assert finding.hint.startswith(f'write the text in quotes, such as {keyword}="')
    shown = finding.frames[0]
    assert shown.caret is not None
    line, col, length = shown.caret
    assert shown.lines[line][col : col + length] == f"{keyword}=1042"
    assert built.title_block == {}


def test_a_second_project_declaration_states_no_title_block(tmp_path: Path) -> None:
    built = built_from(tmp_path, 'Project("Line 3", job="1")\nProject("Other", job="2")')
    assert [f.code for f in built.findings] == ["project-twice"]
    assert built.title_block == {"job": "1"}


def test_a_title_band_too_full_for_the_title_is_a_warning_on_the_sheet(tmp_path: Path) -> None:
    long = "A customer whose name is far longer than any title band has room for"
    built = built_from(
        tmp_path,
        f'Project("Line 3", customer="{long}", drawing="{long}")',
        title="Controls of the line",
    )
    found = package(built)
    [finding] = [f for f in found.findings if f.code == "title-crowded"]
    assert finding.level == "warning"
    assert finding.where.line == 8
    assert finding.problem == "on page 2, the title band has no room for the text of TITLE"


def test_the_hint_for_a_full_title_band_says_what_makes_room(tmp_path: Path) -> None:
    narrow = replace(STYLE, sheet_size=PAPERS["A4"], sheet_layout="portrait")
    wider = "or choose a wider sheet with `sheet_size` or `sheet_layout` in ferrule.toml"

    def hints(head: str, title: str = "Motors") -> list[str]:
        found = package(built_from(tmp_path, head, title=title), narrow)
        return [f.hint.partition(". ")[0] for f in found.findings if f.code == "title-crowded"]

    fields = ("customer", "job", "drawing", "drawn_by", "date", "checked_by")
    full = ", ".join(f'{key}="A1"' for key in fields)
    # The fields leave no room for a short title, and a long title has none without fields.
    told = f"shorten or leave out title-block texts of `Project(...)`, {wider}"
    assert hints(f'Project("Line 3", {full})') == [f"shorten the text of TITLE, or {told}"]
    assert hints('Project("Line 3", customer="A1", job="A1")') == []
    long = "Controls of the line and of the guards around it, with the lamps and the horns"
    assert hints('Project("Line 3")', long) == [f"shorten the text of TITLE, or {told}"]


def test_a_title_band_that_fits_reports_nothing(tmp_path: Path) -> None:
    found = package(built_from(tmp_path, STATED))
    assert [f.code for f in found.findings if f.code == "title-crowded"] == []
