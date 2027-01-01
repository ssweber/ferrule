"""`ferrule unlock` deletes the lines of a name from the lock, and the next build works them out again."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

import ferrule
from ferrule import cli
from ferrule import unlock as unlock_module

PANEL = """from ferrule import *
from ferrule.hardware.generic import ControlRelay, LimitSwitch
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    LS1, LS2, LS3 = [LimitSwitch(f"LS{n}") for n in (1, 2, 3)]
    R1, R2, R3 = [ControlRelay(f"R{n}").spare("contact") for n in (1, 2, 3)]
    TB = Strip("TB", A=Bank(4), T=Terminals(2))
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1.no) as ONE: load(R1)
        with wire(LS2.no, TB[5]): load(R2)
        with wire(LS3.no): feed(TB.A)
    with power(TB.A, ret=N): load(R3)
"""
WIRES = {
    "P > LS1:13": "P",
    "P > LS2:13": "P",
    "P > LS3:13": "P",
    "LS1:14 > R1:A1": "1",
    "LS2:14 > TB:5": "2",
    "TB:5 > R2:A1": "2",
    "LS3:14 > TB:1": "3",
    "TB:1 > R3:A1": "3",
    "N > R1:A2": "N",
    "N > R2:A2": "N",
    "N > R3:A2": "N",
}


@pytest.fixture
def lock(tmp_path: Path) -> Path:
    """Return the lock that a build of PANEL wrote."""
    save(tmp_path / "panel.ferrule.lock", PANEL)
    return tmp_path / "panel.ferrule.lock"


def save(lock: Path, drawing: str) -> dict[str, str | None]:
    """Build *drawing* beside *lock*, write the lock, and return the number at each pin."""
    path = lock.with_name("panel.py")
    path.write_text(drawing, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert built.errors == []
    ferrule.write_lock(built)
    return {str(pin): p.name for p in built.points for pin in p.pins}


def unlock(lock: Path, *args: str) -> int:
    return cli.main(["unlock", str(lock.with_name("panel.py")), *args])


def wires(lock: Path) -> dict[str, str]:
    return tomllib.loads(lock.read_text(encoding="utf-8"))["wires"]


@pytest.mark.parametrize(
    ("name", "gone"),
    [
        ("1", {"LS1:14 > R1:A1"}),
        ("LS1:14", {"LS1:14 > R1:A1"}),
        ("TB:5", {"LS2:14 > TB:5", "TB:5 > R2:A1"}),
        ("2", {"LS2:14 > TB:5", "TB:5 > R2:A1"}),
        ("LS3:14", {"LS3:14 > TB:1"}),
        ("N", {"N > R1:A2", "N > R2:A2", "N > R3:A2"}),
    ],
)
def test_a_name_frees_each_line_that_has_it(
    lock: Path, capsys: pytest.CaptureFixture[str], name: str, gone: set[str]
) -> None:
    assert wires(lock) == WIRES
    before = {path.name: path.read_bytes() for path in lock.parent.iterdir()}
    capsys.readouterr()
    assert unlock(lock, name) == 0
    after = {path.name: path.read_bytes() for path in lock.parent.iterdir()}
    # The command writes no other file.
    assert {n for n in before | after if before.get(n) != after.get(n)} == {"panel.ferrule.lock"}
    assert wires(lock) == {wire: n for wire, n in WIRES.items() if wire not in gone}
    noun = "wire" if len(gone) == 1 else "wires"
    first, *lines = capsys.readouterr().out.splitlines()
    assert first == f"Freed {len(gone)} {noun}. The next build works them out again:"
    assert {*lines} == {f"  {wire} ({WIRES[wire]})" for wire in gone}


def test_a_wire_that_is_freed_gets_the_terminal_that_a_build_picks(lock: Path) -> None:
    text = lock.read_text(encoding="utf-8")
    lock.write_text(text.replace('"TB:1 > R3:A1"', '"TB:4 > R3:A1"'), encoding="utf-8")
    save(lock, PANEL)
    assert "TB:4 > R3:A1" in wires(lock)
    assert unlock(lock, "TB:4") == 0
    # The other wire of the number is still in the lock, so the number stays.
    save(lock, PANEL)
    assert wires(lock) == WIRES


def test_a_freed_number_is_never_used_again(lock: Path) -> None:
    # 3 is the highest number, so nothing else in the lock keeps the build from using it again.
    lock.write_text(lock.read_text("utf-8").replace('highest_used = "3"\n', ""), "utf-8")
    assert unlock(lock, "3") == 0
    assert save(lock, PANEL)["LS3:14"] == "4"
    # A lower number leaves the mark at 4.
    assert unlock(lock, "1") == 0
    assert tomllib.loads(lock.read_text("utf-8"))["highest_used"] == "4"
    assert save(lock, PANEL)["LS1:14"] == "5"


def test_the_other_lines_and_the_comments_stay(lock: Path) -> None:
    text = lock.read_text(encoding="utf-8")
    text = text.replace('R1:A1" = "1"', 'R1:A1" = "1"  # the pump').replace(
        "[wires]", "[wires] # all"
    )
    lock.write_text(text, encoding="utf-8")
    assert unlock(lock, "TB:5") == 0
    gone = '"LS2:14 > TB:5" = "2"\n"TB:5 > R2:A1" = "2"\n'
    assert gone in text and lock.read_text(encoding="utf-8") == text.replace(gone, "")


@pytest.mark.parametrize(
    ("name", "near"),
    [("9", "3, 2, 1"), ("ls1:14", "LS1:14, "), ("LS1", ""), ("nothing like it", "")],
)
def test_a_name_in_no_line_changes_nothing(
    lock: Path, capsys: pytest.CaptureFixture[str], name: str, near: str
) -> None:
    before = lock.read_bytes()
    capsys.readouterr()
    assert unlock(lock, name) == 1
    out = capsys.readouterr().out
    assert out.startswith(f"No line of the lock has {name}, so nothing changed.")
    assert f"The nearest names are {near}" in out if near else True
    assert lock.read_bytes() == before


@pytest.mark.parametrize("text", ['wires = {"A > B" = "1"}\n', 'wires."A > B" = "1"\n'])
def test_a_lock_that_the_command_cannot_edit_stays(
    lock: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    lock.write_text(text, encoding="utf-8")
    assert unlock(lock, "1") == 1
    assert "Write one wire on each line under [wires]." in capsys.readouterr().out
    assert lock.read_text(encoding="utf-8") == text


@pytest.mark.parametrize("uv", [True, False])
def test_the_command_needs_a_lock_in_the_new_format(
    lock: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, uv: bool
) -> None:
    # `uv run` sets this variable. The message then names the command as the user types it.
    monkeypatch.delenv("UV_RUN_RECURSION_DEPTH", raising=False)
    if uv:
        monkeypatch.setenv("UV_RUN_RECURSION_DEPTH", "1")
    text = '[numbers]\n"1" = ["LS1:14"]\n'
    lock.write_text(text, encoding="utf-8")
    assert unlock(lock, "1") == 1
    run = "uv run ferrule lock" if uv else "ferrule lock"
    assert f"Run `{run}` first" in capsys.readouterr().out
    assert lock.read_text(encoding="utf-8") == text


@pytest.mark.parametrize("text", ["with Sheet(:\n", PANEL + "missing\n"])
def test_the_command_works_when_the_drawing_does_not_run(lock: Path, text: str) -> None:
    lock.with_name("panel.py").write_text(text, encoding="utf-8")
    assert unlock(lock, "LS1:14") == 0
    assert "LS1:14 > R1:A1" not in wires(lock)


@pytest.mark.parametrize("text", ['[wires]\n"A > B" = \n', '[wires]\n"A > B" = "1"\n"C" = "1"\n'])
def test_a_lock_with_a_mistake_stays(
    lock: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    lock.write_text(text, encoding="utf-8")
    assert unlock(lock, "1") == 1
    out = capsys.readouterr().out
    assert "[lock-" in out and "Correct it first." in out
    assert lock.read_text(encoding="utf-8") == text


def test_a_drawing_with_no_lock(lock: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lock.unlink()
    assert unlock(lock, "1") == 1
    assert "so there is nothing to free." in capsys.readouterr().out
    assert not lock.exists()


def test_a_lock_that_changed_while_the_command_ran_stays(
    lock: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    text = '[wires]\n"LS1:14 > R1:A1" = "7"\n'

    def meanwhile(*args: object) -> object:
        lock.write_text(text, encoding="utf-8")
        return unlock_module.unlock(*args)  # ty: ignore[invalid-argument-type]

    monkeypatch.setattr(cli, "unlock", meanwhile)
    assert unlock(lock, "1") == 1
    assert "changed meanwhile" in capsys.readouterr().out
    assert lock.read_text(encoding="utf-8") == text


@pytest.mark.parametrize("value", ["true", '"27A"', "[1]", '"0"', '""'])
def test_a_mark_that_is_no_number_is_a_finding(lock: Path, value: str) -> None:
    lock.write_text(f"version = 2\nhighest_used = {value}\n\n[wires]\n", encoding="utf-8")
    built = ferrule.build(ferrule.record(lock.with_name("panel.py")))
    (error,) = built.errors
    assert (error.code, error.where.line) == ("lock-value", 2)
    assert not ferrule.write_lock(built)


@pytest.mark.parametrize("value", ['"40"', "40"])
def test_the_build_numbers_on_from_the_mark(lock: Path, value: str) -> None:
    lock.write_text(f"highest_used = {value}\n", encoding="utf-8")
    assert save(lock, PANEL)["LS1:14"] == "41"


@pytest.mark.parametrize("options", [[], ["--"]])
def test_a_tag_that_starts_with_a_dash(lock: Path, options: list[str]) -> None:
    lock.unlink()
    save(lock, PANEL.replace('f"R{n}"', 'f"-R{n}"'))
    assert unlock(lock, *options, "-R1:A1") == 0
    assert "LS1:14 > -R1:A1" not in wires(lock)
