"""The style preset that ferrule.toml or pyproject.toml names (decisions #173, #234)."""

from __future__ import annotations

from pathlib import Path

import pytest

from ferrule.cli import main
from ferrule.config import preset
from ferrule.style import PRESETS

PANEL = """\
from ferrule import *
from ferrule.hardware.generic import *
DC_24V, DC_0V = Rail("DC_24V"), Rail("DC_0V")
with Location("Main"):
    R1 = ControlRelay("R1").pin(Return, DC_0V).unused("13", "14")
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
