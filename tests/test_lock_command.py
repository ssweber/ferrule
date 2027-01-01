"""`ferrule lock` freezes what the build picked, `ferrule build` doesn't, and a page says DRAFT until then."""

from __future__ import annotations

import ast
import json
import shlex
import tomllib
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import pytest
from crossed import cross
from test_chain import FOUR, THREE, coils
from test_lock import COLON_CHAIN
from test_terminals import BANK, COMBED, NAMED, SEPARATE, SPACES, THROUGH, WIRED, colliding

import ferrule
from ferrule import fonts
from ferrule.built import BuiltProject
from ferrule.cli import main
from ferrule.cover import covers
from ferrule.frame import Frame, border
from ferrule.grid.page import draw, package
from ferrule.scene import Group, Scene, Text
from ferrule.style import PAPERS, PRESETS, Style

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
Project("Line 3")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
"""


def drawing(*numbers: int, wrote: str = "") -> str:
    """Return a drawing with a row for each of *numbers*: the switch LS1 and the relay R1 for 1, and so on.

    *wrote* is what the first row writes behind its switch, such as '("7")'.
    """
    text = HEAD
    for n in numbers:
        text += f'    LS{n} = LimitSwitch("LS{n}")\n'
        text += f'    R{n} = ControlRelay("R{n}").spare("contact")\n'
    text += 'with Sheet("S"):\n    with power(P, ret=N):\n'
    for n in numbers:
        text += f"        with wire(LS{n}.no{wrote if n == numbers[0] else ''}): load(R{n})\n"
    return text


# The rows of `drawing(1, 2)`.
ROWS = "        with wire(LS1.no): load(R1)\n        with wire(LS2.no): load(R2)\n"


def both_from(contact: str) -> str:
    """Return the rows that feed both relays from *contact*."""
    return f"        with wire({contact}):\n            load(R1)\n            load(R2)\n"


class Panel:
    """A drawing in a folder of its own, and what the commands say about it and write."""

    def __init__(self, folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.folder, self.capsys = folder, capsys
        self.lock, self.path = folder / "panel.ferrule.lock", folder / "panel.py"
        (folder / "ferrule.toml").write_text('style = "us"\n', encoding="utf-8")

    def run(self, command: str, text: str | None = None, *options: str, code: int = 0) -> str:
        """Save *text*, run *command* on it, check its exit code, and return what it printed."""
        path = self.path
        if text is not None:
            path.write_text(text, encoding="utf-8")
        self.capsys.readouterr()
        form = [] if "--json" in options else ["--concise"]
        assert main([command, *form, *options, str(path)]) == code
        return self.capsys.readouterr().out

    def pages(self) -> list[str]:
        return [p.read_text("utf-8") for p in sorted(self.folder.glob("panel.page-*.svg"))]

    def draft(self) -> bool:
        """Say whether the pages say DRAFT. The cover and the other pages have to agree.

        A page says it above the border and in the title band.
        """
        (words,) = {page.count(">DRAFT<") for page in self.pages()}
        assert words in (0, 2)
        for name in LISTS:
            lines = (self.folder / f"panel.{name}.csv").read_text("utf-8").splitlines()
            said = "DRAFT: " in lines[0]
            # A list with only its header has nothing that can still change.
            assert said == (words == 2 and len(lines) > 1)
        assert self.first("bom") == "Part,Type,Maker,Description,Quantity,Tags"
        return words == 2

    def first(self, name: str) -> str:
        """Return the first line of the list *name*."""
        text = (self.folder / f"panel.{name}.csv").read_text("utf-8").splitlines()[0]
        # A line with a comma or a quote stands in quotes in a CSV file.
        return text[1:-1].replace('""', '"') if text.startswith('"') else text

    def note(self, why: str) -> str:
        """Return the line about a draft that `ferrule lock` ends, for the reason *why*."""
        path = str(self.path)
        # The folder of a test has a backslash in its path on Windows only.
        path = f'"{path}"' if "\\" in path else path
        return f"DRAFT: {why}. Run `ferrule lock {path}` before you print markers."

    def numbers(self) -> dict[str, str]:
        """Return the number of each wire of the wire list that starts at a switch."""
        lines = (self.folder / "panel.wires.csv").read_text("utf-8").splitlines()
        # The list of a draft starts with a line of its own.
        rows = [line.split(",") for line in lines if "DRAFT: " not in line]
        return {start: number for number, start, *_ in rows if start.startswith("LS")}

    def files(self) -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in self.folder.iterdir() if p.is_file()}


# The lists that print a number or a terminal.
LISTS = ("wires", "terminals", "field", "io")


@pytest.fixture
def panel(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> Panel:
    # `uv run pytest` sets it, and the command that a line names then starts with "uv run".
    monkeypatch.delenv("UV_RUN_RECURSION_DEPTH", raising=False)
    return Panel(tmp_path, capsys)


def test_the_build_writes_no_lock_and_says_draft(panel: Panel) -> None:
    out = panel.run("build", drawing(1, 2), "--strict")
    note = panel.note("6 wires are not locked")
    assert out.endswith(f"\n{note}\n")
    run = "Run `ferrule lock panel.py` before you print markers."
    assert panel.first("wires") == f"DRAFT: 6 wires are not locked. {run}"
    # The cover is one of the two pages.
    assert len(panel.pages()) == 2 and panel.draft()
    assert not panel.lock.exists()
    first = panel.files()
    panel.run("build")
    assert panel.files() == first


def test_check_says_nothing_about_a_draft(panel: Panel) -> None:
    assert panel.run("check", drawing(1, 2)) == "0 errors, 0 warnings.\n"
    assert set(panel.files()) == {"panel.py", "ferrule.toml"}


def test_the_json_of_a_draft_stays_whole(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(drawing(1), encoding="utf-8")
    main(["build", "--json", str(path)])
    printed = capsys.readouterr()
    assert isinstance(json.loads(printed.out), list)
    assert "DRAFT: 3 wires are not locked." in printed.err


def test_before_the_lock_the_numbers_follow_the_rows(panel: Panel) -> None:
    for rows in ((1, 2, 3), (1, 3), (4, 1, 3), (3,)):
        out = panel.run("build", drawing(*rows))
        assert out.startswith("0 errors, 0 warnings.\n")
        assert panel.numbers() == {f"LS{n}:14": str(at) for at, n in enumerate(rows, 1)}
    # A draft used the numbers 2 and 3. No marker has them, so they are free.
    panel.run("lock")
    assert tomllib.loads(panel.lock.read_text("utf-8")) == {
        "version": 2,
        "highest_used": "1",
        "wires": {"P > LS3:13": "P", "LS3:14 > R3:A1": "1", "N > R3:A2": "N"},
    }


def test_lock_writes_the_files_of_a_build_that_reads_the_lock(panel: Panel) -> None:
    out = panel.run("lock", drawing(1, 2))
    assert "panel.ferrule.lock: 6 new wires.\n" in out
    assert "DRAFT" not in out and not panel.draft()
    locked = panel.files()
    out = panel.run("build")
    assert "DRAFT" not in out and "Wrote" not in out
    assert panel.files() == locked
    assert "panel.ferrule.lock already fits the drawing.\n" in panel.run("lock")
    assert panel.files() == locked


def test_a_new_wire_brings_the_draft_back(panel: Panel) -> None:
    panel.run("lock", drawing(1, 2))
    lock = panel.lock.read_bytes()
    # The locked wires keep their numbers, and the new one has a free number.
    out = panel.run("build", drawing(3, 2, 1))
    assert panel.note("3 wires are not locked") in out
    assert panel.draft()
    assert panel.numbers() == {"LS1:14": "1", "LS2:14": "2", "LS3:14": "3"}
    # The number of the new wire goes to another wire while nobody locks it.
    panel.run("build", drawing(4, 2, 1))
    assert panel.numbers() == {"LS1:14": "1", "LS2:14": "2", "LS4:14": "3"}
    assert panel.lock.read_bytes() == lock
    panel.run("lock")
    assert not panel.draft()
    panel.run("build", drawing(3, 4, 2, 1))
    assert panel.numbers() == {"LS1:14": "1", "LS2:14": "2", "LS4:14": "3", "LS3:14": "4"}


def test_a_wire_with_another_end_or_no_wire_is_a_draft_until_the_lock_fits(panel: Panel) -> None:
    panel.run("lock", drawing(1, 2))
    gone = "3 wires in the lock are not in the drawing any more"
    assert panel.note(gone) in panel.run("build", drawing(1))
    assert panel.draft()
    out = panel.run("build", drawing(1, 3))
    assert panel.note(f"3 wires are not locked and {gone}") in out
    # LS1 now feeds both relays. The wire keeps the number 1, and the lock lacks its end at R2.
    both = drawing(1, 2).replace('LimitSwitch("LS2")', 'LimitSwitch("LS2").spare()')
    out = panel.run("build", both.replace(ROWS, both_from("LS1.no")))
    gone = "2 wires in the lock are not in the drawing any more"
    assert panel.note(f"1 wire is not locked and {gone}") in out
    assert panel.numbers() == {"LS1:14": "1"}
    panel.run("lock")
    assert not panel.draft()


def test_a_drawing_with_only_the_wires_of_its_rails_is_a_draft_too(panel: Panel) -> None:
    out = panel.run("build", BANK)
    assert panel.note("8 wires are not locked") in out
    panel.run("lock")
    # The lock keeps their terminals.
    assert "DRAFT" not in panel.run("build") and not panel.draft()


def test_a_drawing_with_no_wire_is_no_draft(panel: Panel) -> None:
    rows = drawing(1).partition('with Sheet("S")')[0]
    text = rows.replace('("LS1")', '("LS1").spare()').replace('.spare("contact")', ".spare()")
    assert "DRAFT" not in panel.run("build", text) and not panel.draft()
    assert not panel.lock.exists()


@pytest.mark.parametrize("locked", [False, True])
def test_a_number_that_a_row_wrote_never_comes_back_on_another_wire(
    panel: Panel, locked: bool
) -> None:
    if locked:
        panel.run("lock", drawing(1, wrote='("7")'))
    out = panel.run("build", drawing(1, wrote='("9")'))
    why = "1 wire has another number in the lock" if locked else "3 wires are not locked"
    assert panel.note(why) in out
    assert panel.draft()
    panel.run("lock")
    assert "DRAFT" not in panel.run("build") and not panel.draft()
    panel.run("build", drawing(2))
    assert panel.numbers() == {"LS2:14": "10"}


def test_a_build_with_an_error_locks_nothing(panel: Panel) -> None:
    out = panel.run("lock", drawing(1, 2).replace(", ret=N", ""), code=1)
    assert "panel.ferrule.lock. Fix the errors, and run `ferrule lock " in out
    assert not panel.lock.exists()
    # The place above the border says NOT CLEAN, and the title band still says DRAFT.
    for page in panel.pages():
        assert ">NOT CLEAN: the build found 2 errors." in page and page.count(">DRAFT<") == 1
    for name in LISTS:
        lines = (panel.folder / f"panel.{name}.csv").read_text("utf-8").splitlines()
        assert lines[0].startswith("NOT CLEAN: ") and not lines[1].startswith("DRAFT")
    # The command that the line about a draft names would lock nothing.
    assert "DRAFT" not in panel.run("build", code=1)


def test_the_line_names_the_command_with_the_options_of_the_build(
    panel: Panel, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(panel.folder)
    monkeypatch.setenv("UV_RUN_RECURSION_DEPTH", "1")
    names = panel.folder / "my names.csv"
    names.write_text("Address,Data Type,Modbus Address,Function Code,Nickname\n", "utf-8")
    out = panel.run("build", drawing(1), "--out", "pkg", "--nicknames", str(names))
    command = out.rpartition("Run `")[2].partition("`")[0]
    assert command == 'uv run ferrule lock panel.py --out pkg --nicknames "my names.csv"'
    # A list can go to somebody else, so its command names only the drawing file.
    first = (panel.folder / "pkg" / "panel.wires.csv").read_text("utf-8").splitlines()[0]
    assert "Run `ferrule lock panel.py` before" in first
    # The command does what the line says: nothing in the folder is a draft any more.
    assert main(shlex.split(command)[3:]) == 0
    assert "DRAFT" not in "".join(
        p.read_text("utf-8") for p in (panel.folder / "pkg").glob("*.*v*")
    )
    assert [p.name for p in panel.folder.glob("*.svg")] == []


@pytest.mark.parametrize("name", ["panel(1).py", "my panel.py", "sub\\panel.py"])
def test_the_command_puts_the_path_in_quotes(name: str) -> None:
    assert ferrule.lock.lock_command(name) == f'ferrule lock "{name}"'


def test_the_command_can_name_a_file_that_starts_with_a_dash(
    panel: Panel, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(panel.folder)
    Path("-panel.py").write_text(drawing(1), "utf-8")
    command = ferrule.lock.lock_command("-panel.py", out=Path("-pkg"))
    assert command == "ferrule lock ./-panel.py --out ./-pkg"
    assert main(shlex.split(command)[1:]) == 0 and Path("-panel.ferrule.lock").exists()


@pytest.mark.parametrize("name", ["$HOME.py", 'a"b.py', "a`b.py", ""])
def test_the_command_leaves_out_a_path_that_a_shell_would_change(name: str) -> None:
    assert ferrule.lock.lock_command(name) == "ferrule lock"
    assert ferrule.lock.lock_command("panel.py", out=Path(name or "$x")) == "ferrule lock"


def test_lock_writes_no_page_when_it_cannot_write_the_lock(
    panel: Panel, monkeypatch: pytest.MonkeyPatch
) -> None:
    def held(self: Path, *args: object, **kwargs: object) -> int:
        raise PermissionError(13, "Permission denied")

    path = panel.folder / "panel.py"
    path.write_text(drawing(1), encoding="utf-8")
    before = panel.files()
    monkeypatch.setattr(Path, "write_bytes", held)
    out = panel.run("lock", code=1)
    # A page without DRAFT would say that the lock has its numbers.
    assert "Could not open" in out and "so ferrule wrote no file." in out
    assert panel.files() == before


def test_a_warning_about_a_marker_stays_until_the_lock(panel: Panel) -> None:
    joined = drawing(1, 2) + '    with power(LS1["14"], ret=N): load(R2)\n'
    panel.run("lock", drawing(1, 2))
    # When a person undoes the edit, the drawing fits the lock again.
    assert "lock-renumbered" in panel.run("build", joined)
    assert "lock-renumbered" not in panel.run("build", drawing(1, 2))
    assert not panel.draft()
    for command in ("build", "build", "lock"):
        out = panel.run(command, joined)
        assert "warning[lock-renumbered]: The lock has 2 at LS2:14" in out
    assert "lock-renumbered" not in panel.run("build")


def test_the_lock_never_says_that_it_fits_when_it_cannot_be_written(panel: Panel) -> None:
    panel.run("lock", drawing(1))
    text = panel.lock.read_text("utf-8")
    split = text.replace('highest_used = "1"', 'highest_used = """\n1"""')
    panel.lock.write_text(split, "utf-8")
    # The lock needs no change yet.
    assert "panel.ferrule.lock already fits the drawing.\n" in panel.run("lock")
    before = panel.lock.read_bytes()
    out = panel.run("lock", drawing(1, 2), code=1)
    line = before.splitlines().index(b"[wires]") + 1
    assert f"panel.ferrule.lock:{line}" in out and "error[lock-layout]" in out, out
    assert "Fix the errors" in out and "already fits" not in out
    assert panel.lock.read_bytes() == before
    out = panel.run("build", None, "--json", code=1)
    (hint,) = [f["hint"] for f in json.loads(out) if f["code"] == "lock-layout"]
    assert "write version and highest_used on lines of their own above it" in hint


# ── what an edit does to a lock ─────────────────────────────────────────


def test_lock_freezes_the_wires_of_an_edited_chain(panel: Panel) -> None:
    panel.run("lock", THREE)
    out = panel.run("build", FOUR)
    # They are the wire from R3 to R4 and the one at the return of R4.
    assert panel.note("2 wires are not locked") in out and panel.draft()
    out = panel.run("lock")
    assert "panel.ferrule.lock: 2 new wires.\n" in out and not panel.draft()
    locked = tomllib.loads(panel.lock.read_text("utf-8"))["wires"]
    path = ("LS1:14", "R1:A1", "R2:A1", "R3:A1", "R4:A1")
    assert {f"{a} > {b}" for a, b in pairwise(path)} <= locked.keys()
    # Another order of the rows is another order of the wires.
    panel.run("build", coils(1, 2, 4, 3))
    assert panel.draft()


def test_what_the_lock_cannot_hold_keeps_the_draft_and_says_what_to_change(panel: Panel) -> None:
    text = colliding(2)
    why = "the lock can't hold 2 wires. The warning lock-name says what to change."
    out = panel.run("build", text)
    assert f" {why[0].upper()}{why[1:]}\n" in out
    assert "warning[lock-name]" in out
    # `ferrule lock` says the same. It would do nothing a second time, so the line names no command.
    out = panel.run("lock")
    assert f"\nDRAFT: {why}\n" in out and "Run `" not in out
    assert panel.draft()
    renamed = text.replace('ControlRelay("R1")', 'ControlRelay("R2")')
    panel.run("lock", renamed)
    assert not panel.draft()


def test_a_wire_with_no_terminal_keeps_the_draft(panel: Panel) -> None:
    text = BANK.replace("Bank(2)", "Bank(2, wires=1)")
    out = panel.run("lock", text)
    assert "warning[strip-too-small]" in out and panel.draft()
    assert "no terminal. The warning strip-too-small says what to change.\n" in out


def test_a_renamed_device_takes_the_terminal_that_is_free(panel: Panel) -> None:
    panel.run("lock", BANK)
    # Each terminal of the bank is full, and the terminal of R3 is free without an edit of the lock.
    out = panel.run("lock", BANK.replace('"R3"', '"R7"'))
    assert "strip-too-small" not in out and not panel.draft()


def test_a_chain_through_two_pins_that_print_alike_keeps_the_draft(panel: Panel) -> None:
    # The pin A:1 of R2 and the pin 1 of R2:A both print as R2:A:1.
    other = 'class Other(Device):\n    coil = Load("1", Return("A2"), default=True)\n\n\n'
    text = COLON_CHAIN.replace("P, N1 = Rail", f"{other}P, N1 = Rail").replace(
        "    R3 = ", '    R9 = Other("R2:A").pin(Return, N1)\n    R3 = '
    )
    text += "            load(R9)\n"
    why = "the lock can't hold 3 wires. The warning lock-name says what to change."
    for command in ("lock", "lock", "build"):
        out = panel.run(command, text)
        assert f"\nDRAFT: {why}\n" in out and panel.draft()
    panel.run("lock", text.replace('"R2:A"', '"R9"'))
    assert not panel.draft()


Picked = tuple[dict[frozenset[str], str | None], dict[str, str]]


def picked(path: Path) -> Picked:
    """Return the number of each wire and the terminal of each key."""
    built = ferrule.build(ferrule.record(path))
    return (
        {frozenset((str(w.start), str(w.end))): w.number for w in built.wires},
        {t.key: str(t.number) for t in built.terminals},
    )


def in_reverse(text: str) -> str:
    """Return the drawing *text* with the rows of each block, and the blocks of each sheet, in reverse.

    A block with a row that names a point with `as` stays, because other rows can start there. So
    does the body of a `chain()`, whose order is that of the wires.
    """
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if not isinstance(node, ast.With):
            continue
        call = node.items[-1].context_expr
        if not isinstance(call, ast.Call) or getattr(call.func, "id", "") not in (
            "Sheet",
            "power",
            "wire",
        ):
            continue
        stored = (n for each in node.body for n in ast.walk(each) if isinstance(n, ast.Name))
        if not any(isinstance(n.ctx, ast.Store) for n in stored):
            node.body.reverse()
    return ast.unparse(tree)


CHAINS_LOCKED = {
    "three coils": THREE,
    "four coils": FOUR,
    "another order": coils(3, 1, 2),
    "the middle one left": coils(1, 3),
    "a device joined in the middle": coils(1, 9, 2, 3),
    "one in place of another": coils(9, 4, 3, 1),
    "a wire for each of three coils": coils(1, 2, 3, block=""),
    "a wire for each of two coils": coils(3, 1, block=""),
    "a pin with a colon": COLON_CHAIN,
}
BANKS_LOCKED = {
    "a bank": BANK,
    "a bank and named terminals": NAMED,
    "a comb": COMBED,
    "a wire between banks": WIRED,
    "two banks": SEPARATE,
    "names with a space": SPACES,
    "three strips": THROUGH,
    "a bank with no room": BANK.replace("Bank(2)", "Bank(2, wires=1)"),
    "two wires with one key": colliding(2),
    "another relay on a bank": BANK.replace('"R3"', '"R7"'),
}
TWO_WITH_ONE_KEY = BANKS_LOCKED["two wires with one key"]
"""A drawing with two wires of one name. The lock can't hold them."""
HOLD_ONE_OF_THE_TWO = {
    BANKS_LOCKED[name]
    for name in (
        "a bank",
        "a comb",
        "a wire between banks",
        "two banks",
        "a bank with no room",
        "another relay on a bank",
    )
}
"""The drawings whose lock has the number of one of these two wires."""


def edits() -> list[object]:
    """Return a case for each two drawings of one kind, as a drawing and what an edit makes of it."""
    return [
        *cross(CHAINS_LOCKED, CHAINS_LOCKED),
        *cross(BANKS_LOCKED, BANKS_LOCKED),
    ]


@pytest.mark.parametrize(("first", "second"), edits())
def test_after_the_lock_no_order_of_the_rows_changes_a_pick(
    tmp_path: Path, first: str, second: str
) -> None:
    """Lock a drawing, edit it, and lock it again. Then the lock holds each pick, or the note says which not.

    An edit that would drop a number of the lock is an error, and the lock stays as it was.
    """
    path = tmp_path / "panel.py"

    def build(text: str) -> BuiltProject:
        path.write_text(text, encoding="utf-8")
        return ferrule.build(ferrule.record(path))

    built = build(first)
    assert not built.errors
    ferrule.write_lock(built)
    lock = tmp_path / "panel.ferrule.lock"
    held = lock.read_text(encoding="utf-8")
    built = build(second)
    drops = second == TWO_WITH_ONE_KEY and first in HOLD_ONE_OF_THE_TWO
    assert bool(built.errors) == drops
    if drops:
        assert {f.code for f in built.errors} == {"lock-name"}
        assert not ferrule.write_lock(built)
        assert lock.read_text(encoding="utf-8") == held
        return
    draft = picked(path)
    ferrule.write_lock(built)
    # The lock holds what the build before it showed.
    assert picked(path) == draft
    locked = build(second)
    # A second `ferrule lock` changes nothing.
    assert locked.lock_after == locked.lock_text
    codes = {f.code for f in locked.findings}
    said = {c for c in ("strip-too-small", "lock-name") if c in locked.draft_note}
    assert locked.draft == bool(said) and said == codes & {"strip-too-small", "lock-name"}
    if not locked.draft:
        before = picked(path)
        assert not build(in_reverse(second)).draft
        assert picked(path) == before


# ── where DRAFT stands ──────────────────────────────────────────────────


def papers() -> list[object]:
    """Return each preset on each paper, on its long side and on its short side."""
    found: list[object] = []
    for name, preset in PRESETS.items():
        for paper, size in PAPERS.items():
            for layout in ("landscape", "portrait"):
                style = replace(preset, sheet_size=size, sheet_layout=layout)
                found.append(pytest.param(style, id=f"{name}, {paper}, {layout}"))
    return found


def words(scene: Scene) -> list[Text]:
    """Return the texts of the border of *scene*, with its title band and without the note above it."""
    (edge,) = [i for i in scene.items if isinstance(i, Group) and i.classes == ("border",)]
    return [item for item in edge.items if isinstance(item, Text)]


@pytest.mark.parametrize("style", papers())
def test_draft_stands_under_the_sheet_number_and_touches_no_text(
    style: Style, tmp_path: Path
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(drawing(1), encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    pages = package(built, style)
    scenes = [draw(built, pages.pages[0]), *(c.scene for c in covers(built, pages, style))]
    spots = set()
    for scene in scenes:
        (draft,) = [text for text in words(scene) if text.text == "DRAFT"]
        spots.add((draft.x, draft.y))
        others = [text for text in words(scene) if text is not draft]
        (sheet,) = [text for text in others if text.text.startswith("Sheet ")]
        box, band = fonts.box(draft, style), Frame(style).title
        assert sheet.x < box.x and sheet.y < box.y
        assert box.x + box.w < band.x + band.w and box.y + box.h < band.y + band.h
        for other in others:
            near = fonts.box(other, style)
            apart = (
                near.x + near.w <= box.x
                or box.x + box.w <= near.x
                or near.y + near.h <= box.y
                or box.y + box.h <= near.y
            )
            assert apart, other.text
        # The margin says it once more, above the frame and in the middle of the page.
        (note,) = [item for item in scene.items if isinstance(item, Text)]
        above = fonts.box(note, style)
        assert note.text == "DRAFT" and note.x == style.page_width / 2
        assert 0 < above.y and above.y + above.h < style.margin
    # The cover and the sheet have it at one place.
    assert len(spots) == 1


def test_the_border_of_a_locked_page_has_no_other_ink() -> None:
    plain = border("Line 3", "Controls", "2", False, (), None)
    draft = border("Line 3", "Controls", "2", False, (), None, draft=True)
    assert draft[: len(plain)] == plain
    assert len(draft) == len(plain) + 2
