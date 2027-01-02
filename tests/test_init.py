"""`ferrule init` asks its questions and writes two files that build (`ferrule.init`)."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import ferrule
from ferrule.cli import main
from ferrule.config import preset
from ferrule.flow import LEVEL, UPRIGHT, Flow
from ferrule.style import PAPERS

# Each look by its number in the list: its style, the way that its circuits run and its paper.
LOOKS: dict[str, tuple[str, Flow, str]] = {
    "1": ("us", LEVEL, "11x17"),
    "2": ("iec", UPRIGHT, "A3"),
    "3": ("iec", LEVEL, "11x17"),
}
QUESTIONS = 6


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return an empty folder, `bottling-line_2`, which is the current one."""
    path = tmp_path / "bottling-line_2"
    path.mkdir()
    monkeypatch.chdir(path)
    return path


def init(monkeypatch: pytest.MonkeyPatch, *answers: str) -> int:
    """Run `ferrule init` with *answers* as its input, which ends after them."""
    monkeypatch.setattr("sys.stdin", io.StringIO("".join(f"{each}\n" for each in answers)))
    return main(["init"])


def names(folder: Path) -> set[str]:
    return {path.name for path in folder.iterdir()}


def builds_clean(drawing: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Build *drawing*, and check that it has no finding, not even an info, and one page and a cover."""
    capsys.readouterr()
    assert main(["build", str(drawing)]) == 0
    assert capsys.readouterr().out.startswith("0 errors, 0 warnings.\n")
    pages = {path.name for path in drawing.parent.glob("*.svg")}
    assert pages == {f"{drawing.stem}.page-{n}.svg" for n in (1, 2)}


@pytest.mark.parametrize("size", [None, *PAPERS])
@pytest.mark.parametrize("look", LOOKS)
def test_each_look_builds_clean_on_each_paper(
    look: str,
    size: str | None,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """With no *size*, Enter takes the usual paper of the look."""
    number = str(list(PAPERS).index(size) + 1) if size else ""
    assert init(monkeypatch, "", "", "", "", look, number) == 0
    assert names(folder) == {"bottling_line_2.py", "ferrule.toml"}
    drawing = folder / "bottling_line_2.py"
    name, circuits, usual = LOOKS[look]
    found = preset(drawing)
    assert (found.name, found.style.circuits) == (name, circuits)
    assert found.style.sheet_size == PAPERS[size or usual]
    builds_clean(drawing, capsys)


def test_the_files_say_what_the_user_chose_and_no_more(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert init(monkeypatch, "", "Filler and capper", "", "J. Smith", "", "") == 0
    drawing = (folder / "bottling_line_2.py").read_text("utf-8")
    assert drawing.split("\n\n")[1] == (
        'drawing = Project("Bottling Line 2",\n'
        '                  description="Filler and capper",\n'
        '                  drawn_by="J. Smith")'
    )
    comment, *lines = (folder / "ferrule.toml").read_text("utf-8").splitlines()
    assert comment.startswith("# ")
    assert lines == ['style = "us"']


@pytest.mark.parametrize("uv", [False, True])
def test_the_command_at_the_end_runs_as_it_is_printed(
    uv: bool, folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`uv run` starts a command of a project, and says so in the environment."""
    monkeypatch.delenv("UV_RUN_RECURSION_DEPTH", raising=False)
    if uv:
        monkeypatch.setenv("UV_RUN_RECURSION_DEPTH", "1")
    assert init(monkeypatch, *6 * [""]) == 0
    run = "uv run ferrule" if uv else "ferrule"
    printed = capsys.readouterr().out
    assert f"\n    {run} build bottling_line_2.py\n" in printed
    assert printed.endswith(f"\n    {run} cheatsheet\n")


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv")
def test_uv_run_sets_the_variable_that_init_reads(tmp_path: Path) -> None:
    name = "UV_RUN_RECURSION_DEPTH"
    code = f"import os; print({name!r} in os.environ)"
    ran = subprocess.run(
        ["uv", "run", "--no-project", "--python", sys.executable, "python", "-c", code],
        cwd=tmp_path,
        env={key: value for key, value in os.environ.items() if key != name},
        capture_output=True,
        text=True,
        check=True,
    )
    assert ran.stdout.strip() == "True"


@pytest.mark.parametrize(
    ("name", "file"),
    [
        ("Line 2: filler/capper", "line_2_filler_capper.py"),
        ("CON", "panel_con.py"),
        ("COM\N{SUPERSCRIPT ONE}", "panel_com1.py"),
        ("2nd line", "panel_2nd_line.py"),
        ("Class", "panel_class.py"),
        ("Signal", "panel_signal.py"),
        ("Ferrule", "panel_ferrule.py"),
        ("Abfüller Größe", "abfuller_grosse.py"),
        ('The "big" one', "the_big_one.py"),
        ("Back\\slash\\", "back_slash.py"),
        ("\\N{x} {project} %s", "n_x_project_s.py"),
        ("...", "panel.py"),
    ],
)
def test_a_name_with_any_character_gives_files_that_build(
    name: str,
    file: str,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The other three texts of `Project(...)` hold the same characters."""
    assert init(monkeypatch, name, name, name, name, "", "") == 0
    assert names(folder) == {file, "ferrule.toml"}
    project = ferrule.record(folder / file)
    assert project.name == name.strip()
    assert set(project.title_block.stated().values()) == {name.strip()}
    builds_clean(folder / file, capsys)


def test_a_long_name_gives_a_short_file_name(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows and Linux both refuse a file name of 300 characters."""
    assert init(monkeypatch, "Line " * 60, "", "", "", "", "") == 0
    drawing = folder / f"{'_'.join(['line'] * 8)}.py"
    assert ferrule.record(drawing).name == " ".join(["Line"] * 60)


@pytest.mark.parametrize("blank", ["   ", "\t", "\x00\x1b"])
def test_a_blank_answer_takes_the_default(
    blank: str, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert init(monkeypatch, *[blank] * QUESTIONS) == 0
    project = ferrule.record(folder / "bottling_line_2.py")
    assert project.name == "Bottling Line 2"
    assert project.title_block.stated() == {}


def test_a_line_break_in_an_answer_becomes_a_space(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert init(monkeypatch, "Line\r2\N{LINE SEPARATOR}east", "", "", "", "", "") == 0
    assert ferrule.record(folder / "line_2_east.py").name == "Line 2 east"


def test_input_that_python_cannot_decode_writes_nothing(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A pipe can hold bytes that its encoding lacks."""
    piped = io.TextIOWrapper(io.BytesIO(b"Line \xff\n" + b"\n" * 5), encoding="utf-8")
    monkeypatch.setattr("sys.stdin", piped)
    assert main(["init"]) == 1
    assert capsys.readouterr().out.endswith("\nStopped. ferrule init wrote nothing.\n")
    assert names(folder) == set()


@pytest.mark.parametrize(
    ("there", "text", "answers", "said"),
    [
        ("bottling_line_2.py", "mine", (), "This folder already has a file bottling_line_2.py,"),
        ("pump.py", "mine", ("Pump",), "This folder already has a file pump.py,"),
        (
            "bottling_line_2.ferrule.lock",
            "mine",
            (),
            "This folder already has a file bottling_line_2.ferrule.lock,",
        ),
    ],
)
def test_a_file_that_is_there_stops_the_command(
    there: str,
    text: str,
    answers: tuple[str, ...],
    said: str,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (folder / there).write_text(text, encoding="utf-8")
    assert init(monkeypatch, *answers) == 1
    printed = capsys.readouterr().out
    assert said in printed
    last = "Give the package another name, or run it in another folder.\n"
    assert printed.endswith(f"so ferrule init wrote nothing.\n{last}")
    assert printed.count("]: ") == len(answers)
    assert names(folder) == {there}
    assert (folder / there).read_text("utf-8") == text


def test_a_second_drawing_beside_a_locked_one(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A lock without a drawing stops nothing either. The build of the new drawing names it."""
    for name in ("ferrule.toml", "pump.py", "pump.ferrule.lock", "ferrule.lock"):
        (folder / name).write_text("", encoding="utf-8")
    assert init(monkeypatch, "Fan", *[""] * 3) == 0
    (folder / "pump.py").unlink()
    assert init(monkeypatch, "Motor", *[""] * 3) == 0
    capsys.readouterr()
    assert main(["check", "--concise", "motor.py"]) == 0
    assert "info[lock-orphan]: pump.ferrule.lock has no drawing." in capsys.readouterr().out
    assert init(monkeypatch, "Pump") == 1
    assert "This folder already has a file pump.ferrule.lock," in capsys.readouterr().out


@pytest.mark.parametrize(
    ("there", "table"),
    [("ferrule.toml", ""), ("pyproject.toml", "[tool.ferrule]\n"), ("../ferrule.toml", "")],
)
def test_settings_that_are_there_stay_in_use(
    there: str,
    table: str,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The command asks only for the four texts, and writes only the drawing."""
    text = f'{table}style = "iec"\nsheet_size = "A4"\n'
    (folder / there).write_text(text, encoding="utf-8")
    before = names(folder)
    assert init(monkeypatch, *[""] * 4) == 0
    printed = capsys.readouterr().out
    assert f"ferrule reads its settings from {(folder / there).resolve()}," in printed
    assert names(folder) == {*before, "bottling_line_2.py"}
    assert (folder / there).read_text("utf-8") == text
    drawing = folder / "bottling_line_2.py"
    assert preset(drawing).name == "iec"
    builds_clean(drawing, capsys)


def test_a_pyproject_of_another_tool_has_no_settings(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (folder / "pyproject.toml").write_text("[tool.ruff]", encoding="utf-8")
    assert init(monkeypatch, *[""] * QUESTIONS) == 0
    assert "ferrule.toml" in names(folder)


@pytest.mark.parametrize(
    ("there", "left"),
    [("ferrule.toml", set()), ("bottling_line_2.py", {"ferrule.toml"})],
)
def test_a_file_that_appears_during_the_questions_is_kept(
    there: str,
    left: set[str],
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """*left* is what the command wrote before it met the file. It says so."""

    def answer(prompt: str) -> str:
        if prompt.startswith("Number"):
            (folder / there).write_text("mine", encoding="utf-8")
        return ""

    monkeypatch.setattr("builtins.input", answer)
    assert main(["init"]) == 1
    printed = capsys.readouterr().out
    assert f"Could not write {there}: " in printed
    assert {name for name in names(folder) if f"Wrote {name}." in printed} == left
    assert names(folder) == {there, *left}
    assert (folder / there).read_text("utf-8") == "mine"


def test_an_answer_that_is_not_in_the_list_gets_the_question_again(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert init(monkeypatch, "", "", "", "", "4", "iec", "2", "0", "A4", "5") == 0
    printed = capsys.readouterr().out
    for wrong, last in (("4", 3), ("iec", 3), ("0", 5), ("A4", 5)):
        assert f'"{wrong}" is not in the list. Type a number from 1 to {last}.' in printed
    assert printed.count("  3  Ladder with IEC symbols") == 3
    assert printed.count("  4  A3") == 3
    found = preset(folder / "bottling_line_2.py")
    assert (found.name, found.style.sheet_size) == ("iec", PAPERS["A4"])


@pytest.mark.parametrize("stop", [EOFError, KeyboardInterrupt])
@pytest.mark.parametrize("answered", range(QUESTIONS))
def test_a_stop_at_any_question_writes_nothing(
    answered: int,
    stop: type[BaseException],
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    left = iter([""] * answered)

    def answer(prompt: str) -> str:
        for each in left:
            return each
        raise stop

    monkeypatch.setattr("builtins.input", answer)
    assert main(["init"]) == 1
    assert capsys.readouterr().out.endswith("\nStopped. ferrule init wrote nothing.\n")
    assert names(folder) == set()


def test_the_name_of_a_drawing_hides_no_module(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ferrule.init import _file_name

    for module in sys.stdlib_module_names:
        assert _file_name(module).removesuffix(".py") not in sys.stdlib_module_names
