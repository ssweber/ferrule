"""The style preset that ferrule.toml or pyproject.toml names (decisions #173, #234)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

import ferrule.cli
from ferrule.built import BuiltProject
from ferrule.cli import main
from ferrule.config import _folders, preset
from ferrule.flow import LEVEL, UPRIGHT, Flow
from ferrule.grid.page import Package, package
from ferrule.style import PRESETS, Style

PANEL = """\
from ferrule import *
from ferrule.hardware.generic import *
DC_24V, DC_0V = Rail("DC_24V"), Rail("DC_0V")
with Location("Main"):
    R1 = ControlRelay("R1").pin(Return, DC_0V).spare("13", "14")
    LS1 = LimitSwitch("LS1")
with Sheet("S"):
    with power(DC_24V):
        with wire(LS1): load(R1)
"""


@pytest.fixture
def drawing(tmp_path: Path) -> Path:
    """Return a drawing file two folders below *tmp_path*, so a test can put a config above it."""
    folder = tmp_path / "project" / "drawings"
    folder.mkdir(parents=True)
    path = folder / "panel.py"
    path.write_text(PANEL, encoding="utf-8")
    return path


def codes(path: Path) -> list[tuple[str, str]]:
    return [(f.code, f.level) for f in preset(path).findings]


@pytest.mark.parametrize("name", sorted(PRESETS))
def test_a_ferrule_toml_beside_the_drawing_names_the_preset(drawing: Path, name: str) -> None:
    (drawing.parent / "ferrule.toml").write_text(f'style = "{name}"\n', encoding="utf-8")
    found = preset(drawing)
    assert (found.name, found.style, found.file) == (
        name,
        PRESETS[name],
        drawing.parent / "ferrule.toml",
    )
    assert found.findings == ()


def test_a_pyproject_toml_above_the_drawing_names_the_preset(drawing: Path) -> None:
    file = drawing.parent.parent / "pyproject.toml"
    file.write_text('[project]\nname = "x"\n\n[tool.ferrule]\nstyle = "iec"\n', encoding="utf-8")
    found = preset(drawing)
    assert (found.name, found.file, found.findings) == ("iec", file, ())


def test_a_pyproject_toml_without_a_ferrule_table_is_passed_over(drawing: Path) -> None:
    (drawing.parent / "pyproject.toml").write_text(
        "[tool.ruff]\nline-length = 99\n", encoding="utf-8"
    )
    (drawing.parent.parent / "ferrule.toml").write_text('style = "iec"\n', encoding="utf-8")
    assert preset(drawing).name == "iec"


def test_the_nearest_file_counts_and_ferrule_toml_counts_before_pyproject_toml(
    drawing: Path,
) -> None:
    (drawing.parent / "ferrule.toml").write_text('style = "iec"\n', encoding="utf-8")
    (drawing.parent / "pyproject.toml").write_text(
        '[tool.ferrule]\nstyle = "us"\n', encoding="utf-8"
    )
    (drawing.parent.parent / "ferrule.toml").write_text('style = "us"\n', encoding="utf-8")
    assert preset(drawing).name == "iec"


def test_with_no_file_the_pages_draw_in_us_and_an_info_says_so(drawing: Path) -> None:
    found = preset(drawing)
    assert (found.name, found.style, found.file) == ("us", PRESETS["us"], None)
    [note] = found.findings
    assert (note.code, note.level) == ("style-default", "info")
    assert Path(note.where.file) == drawing
    assert note.problem == "no style preset is set, so the pages draw in the us preset"
    assert "[tool.ferrule]" in note.hint


def test_a_ferrule_toml_with_no_style_points_the_info_at_itself(drawing: Path) -> None:
    file = drawing.parent / "ferrule.toml"
    file.write_text("# nothing yet\n", encoding="utf-8")
    [note] = preset(drawing).findings
    assert (note.code, Path(note.where.file)) == ("style-default", file)
    assert note.hint == 'add `style = "us"` or `style = "iec"` to ferrule.toml'


def test_an_unknown_preset_is_an_error_and_the_pages_draw_in_us(drawing: Path) -> None:
    file = drawing.parent / "ferrule.toml"
    file.write_text('# the style\nstyle = "ansi"\n', encoding="utf-8")
    found = preset(drawing)
    assert found.name == "us"
    [error] = found.findings
    assert (error.code, error.level, error.where.line) == ("style-unknown", "error", 2)
    assert error.hint.startswith('write one of "us", "iec"')
    assert error.frames[0].label == "'ansi' is not a style preset"


def test_an_unknown_key_in_tool_ferrule_is_a_warning_on_its_line(drawing: Path) -> None:
    file = drawing.parent / "pyproject.toml"
    file.write_text(
        '[tool.ferrule]\nstyle = "us"\ncustomer = "Acme"\n\n[tool.ruff]\nfoo = 1\n',
        encoding="utf-8",
    )
    found = preset(drawing)
    assert found.name == "us"
    [warning] = found.findings
    assert (warning.code, warning.level, warning.where.line) == ("config-key", "warning", 3)
    assert "Project(...)" in warning.hint


def test_a_file_that_is_not_toml_is_an_error_on_its_line(drawing: Path) -> None:
    (drawing.parent / "ferrule.toml").write_text('style = "us"\nstyle = \n', encoding="utf-8")
    found = preset(drawing)
    assert found.name == "us"
    [error] = found.findings
    assert (error.code, error.level, error.where.line) == ("config-unreadable", "error", 2)


def test_a_tool_ferrule_that_is_not_a_table_is_an_error(drawing: Path) -> None:
    (drawing.parent / "pyproject.toml").write_text('tool.ferrule = "us"\n', encoding="utf-8")
    assert codes(drawing) == [("config-unreadable", "error")]


def test_check_prints_the_note_and_an_unknown_preset_fails_it(
    drawing: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["check", "--concise", str(drawing)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "info[style-default]" in out[0]
    assert out[-1] == "0 errors, 0 warnings, 1 info."
    (drawing.parent / "ferrule.toml").write_text('style = "iec"\n', encoding="utf-8")
    assert main(["check", "--concise", str(drawing)]) == 0
    assert capsys.readouterr().out.splitlines() == ["0 errors, 0 warnings."]
    (drawing.parent / "ferrule.toml").write_text('style = "ansi"\n', encoding="utf-8")
    assert main(["check", "--concise", str(drawing)]) == 1
    assert "error[style-unknown]" in capsys.readouterr().out


@pytest.mark.parametrize("root", [".git", ".hg"])
def test_the_search_stops_at_the_root_of_the_repository(tmp_path: Path, root: str) -> None:
    folder = tmp_path / "repo" / "drawings"
    folder.mkdir(parents=True)
    (tmp_path / "repo" / root).mkdir()
    path = folder / "panel.py"
    path.write_text(PANEL, encoding="utf-8")
    (tmp_path / "ferrule.toml").write_text('style = "iec"\n', encoding="utf-8")
    assert codes(path) == [("style-default", "info")]
    assert preset(path).name == "us"
    (tmp_path / "repo" / "pyproject.toml").write_text(
        '[tool.ferrule]\nstyle = "iec"\n', encoding="utf-8"
    )
    assert (preset(path).name, codes(path)) == ("iec", [])


def test_a_broken_pyproject_toml_above_the_repository_is_not_read(tmp_path: Path) -> None:
    folder = tmp_path / "repo"
    folder.mkdir()
    (folder / ".git").mkdir()
    path = folder / "panel.py"
    path.write_text(PANEL, encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text("[project\n", encoding="utf-8")
    assert codes(path) == [("style-default", "info")]


def test_a_tool_ferrule_header_in_ferrule_toml_says_to_write_style_at_the_top(
    drawing: Path,
) -> None:
    file = drawing.parent / "ferrule.toml"
    file.write_text('# copied\n[tool.ferrule]\nstyle = "iec"\n', encoding="utf-8")
    found = preset(drawing)
    assert found.name == "us"
    warning, note = found.findings
    assert (warning.code, warning.level, warning.where.line) == ("config-key", "warning", 2)
    assert warning.hint == (
        'write `style = "us"` or `style = "iec"` at the top of ferrule.toml,'
        " without the `[tool.ferrule]` header"
    )
    shown = warning.frames[0]
    assert shown.caret is not None
    line, col, length = shown.caret
    assert shown.lines[line][col : col + length] == "[tool.ferrule]"
    assert note.code == "style-default"


def test_a_key_in_an_inline_table_is_found_on_its_line(drawing: Path) -> None:
    (drawing.parent / "pyproject.toml").write_text(
        '[project]\n# style = "us", x = 0\nname = "x"  # x = 0\n[tool]\nferrule = {style = "nope", x = 1}\n',
        encoding="utf-8",
    )
    found = preset(drawing)
    assert [(f.code, f.where.line) for f in found.findings] == [
        ("config-key", 5),
        ("style-unknown", 5),
    ]


def test_the_tests_search_no_folder_above_their_base_folder(
    drawing: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    # conftest.py puts `.git` in the base folder, so a stray config above it can't change a test.
    assert _folders(drawing)[-1] == tmp_path_factory.getbasetemp().resolve()


@pytest.mark.parametrize("value", [True, False])
@pytest.mark.parametrize("name", [*sorted(PRESETS), None])
def test_draw_spares_stands_beside_style(drawing: Path, name: str | None, value: bool) -> None:
    text = f"draw_spares = {str(value).lower()}\n" + (f'style = "{name}"\n' if name else "")
    (drawing.parent / "ferrule.toml").write_text(text, encoding="utf-8")
    found = preset(drawing)
    assert found.style == replace(PRESETS[name or "us"], draw_spares=value)
    assert [f.code for f in found.findings] == ([] if name else ["style-default"])


def test_the_pages_draw_the_spares_when_the_file_does_not_set_draw_spares(drawing: Path) -> None:
    (drawing.parent / "ferrule.toml").write_text('style = "us"\n', encoding="utf-8")
    assert preset(drawing).style.draw_spares is True


@pytest.mark.parametrize("value", ['"false"', "0", "[]"])
def test_a_draw_spares_that_is_not_true_or_false_is_an_error(drawing: Path, value: str) -> None:
    (drawing.parent / "ferrule.toml").write_text(
        f'style = "iec"\ndraw_spares = {value}\n', encoding="utf-8"
    )
    found = preset(drawing)
    assert (found.name, found.style) == ("iec", PRESETS["iec"])
    [error] = found.findings
    assert (error.code, error.level, error.where.line) == ("config-value", "error", 2)
    assert "is not true or false" in error.frames[0].label


@pytest.mark.parametrize(("name", "flow"), [("us", LEVEL), ("iec", UPRIGHT)])
@pytest.mark.parametrize("command", ["check", "build"])
def test_the_commands_draw_each_page_the_way_that_the_preset_runs(
    drawing: Path, monkeypatch: pytest.MonkeyPatch, command: str, name: str, flow: Flow
) -> None:
    """`style = "iec"` gives upright pages, and `style = "us"` level ones (decisions #243)."""
    (drawing.parent / "ferrule.toml").write_text(f'style = "{name}"\n', encoding="utf-8")
    drawn: list[Package] = []

    def kept(built: BuiltProject, style: Style) -> Package:
        drawn.append(package(built, style))
        return drawn[-1]

    monkeypatch.setattr(ferrule.cli, "package", kept)
    main([command, str(drawing)])
    (found,) = drawn
    assert found.pages
    for page in found.pages:
        # The contact stands before the coil along the row: left of it, or over it.
        boxes = [
            symbol.box
            for glyph, symbol in zip(page.placed.grid.glyphs, page.placed.glyphs, strict=True)
            if glyph.device in ("LS1", "R1")
        ]
        contact, coil = boxes
        assert (coil.x > contact.x + contact.w) == (flow == LEVEL)
        assert (coil.y > contact.y + contact.h) == (flow == UPRIGHT)
