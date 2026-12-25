"""`ferrule unlock` deletes one entry of the lock, and the next build derives it again."""

from __future__ import annotations

import re
import shlex
import tomllib
from pathlib import Path

import pytest
from test_build import TUMBLER, build_and_write, rows

import ferrule
from ferrule import cli
from ferrule.lock import without_entry

PANEL = """from ferrule import *
from ferrule.hardware.generic import ControlRelay, LimitSwitch
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    LS1, LS2, LS3 = [LimitSwitch(f"LS{n}") for n in (1, 2, 3)]
    R1, R2, R3 = [ControlRelay(f"R{n}").spare("contact") for n in (1, 2, 3)]
    TB = Strip("TB", A=Bank(4), T=Terminals(2))
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1) as ONE: load(R1)
        with wire(LS2, TB[5]): load(R2)
        with wire(LS3): feed(TB.A)
    with power(TB.A, ret=N): load(R3)
"""
NUMBERS = {"LS1:14": "1", "LS2:14": "2", "LS3:14": "3"}
TERMINALS = {"TB:A LS3:14": "1", "TB:A R3:A1": "1"}

# The screw LS1:14 is full, so the build makes a chain from it.
CHAINED = """from ferrule import *
from ferrule.hardware.generic import ControlRelay, LimitSwitch
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    LS1 = LimitSwitch("LS1")
    R1, R2, R3 = [ControlRelay(f"R{n}").spare("contact") for n in (1, 2, 3)]
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS1):
            load(R1)
            load(R2)
            load(R3)
"""


@pytest.fixture
def lock(tmp_path: Path) -> Path:
    """Return the lock that a build of PANEL wrote."""
    save(tmp_path / "ferrule.lock", PANEL)
    return tmp_path / "ferrule.lock"


def save(lock: Path, drawing: str) -> dict[str, str | None]:
    """Build *drawing* beside *lock*, add its entries to the lock, and return the number at each pin."""
    path = lock.with_name("panel.py")
    path.write_text(drawing, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert built.errors == []
    ferrule.write_lock(built)
    return {str(pin): p.name for p in built.points for pin in p.pins}


def unlock(lock: Path, *args: str) -> int:
    return cli.main(["unlock", str(lock.with_name("panel.py")), *args])


def printed(text: str) -> list[list[str]]:
    """Return the arguments of each `ferrule unlock` command in *text*, as a shell passes them."""
    found = re.findall(r'ferrule (unlock "[^"]*" --table \w+ (?:-- )?"[^"]*")', text)
    return [shlex.split(command.replace("\\", "/")) for command in found]


def read(lock: Path) -> dict[str, dict[str, str]]:
    return tomllib.loads(lock.read_text(encoding="utf-8-sig"))


@pytest.mark.parametrize(
    ("name", "table", "key"),
    [
        ("1", "numbers", "LS1:14"),
        ("LS1:14", "numbers", "LS1:14"),
        ("R1:A1", "numbers", "LS1:14"),
        ("ONE", "numbers", "LS1:14"),
        ("TB:5", "numbers", "LS2:14"),
        ("TB:A", "numbers", "LS3:14"),
        ("TB:A R3:A1", "terminals", "TB:A R3:A1"),
    ],
)
def test_a_name_that_the_drawing_prints_frees_its_entry(
    lock: Path, name: str, table: str, key: str
) -> None:
    before = {path.name: path.read_bytes() for path in lock.parent.iterdir()}
    assert unlock(lock, name) == 0
    after = {path.name: path.read_bytes() for path in lock.parent.iterdir()}
    # The command writes no other file.
    assert {n for n in before | after if before.get(n) != after.get(n)} == {"ferrule.lock"}
    expected = {"numbers": dict(NUMBERS), "terminals": dict(TERMINALS)}
    del expected[table][key]
    assert read(lock) == expected | {"highest_used": "3"}


def test_a_terminal_that_one_wire_uses_is_freed_by_its_name(lock: Path) -> None:
    text = lock.read_text(encoding="utf-8")
    lock.write_text(text.replace('"TB:A R3:A1" = "1"', '"TB:A R3:A1" = "4"'), encoding="utf-8")
    assert unlock(lock, "TB:4") == 0
    assert read(lock)["terminals"] == {"TB:A LS3:14": "1"}
    # The build picks the first terminal that has room again.
    save(lock, PANEL)
    assert read(lock)["terminals"] == TERMINALS


def test_a_freed_number_is_never_used_again(lock: Path) -> None:
    # 3 is the highest number, so nothing else in the lock keeps the build from using it again.
    assert unlock(lock, "3") == 0
    assert save(lock, PANEL)["LS3:14"] == "4"
    assert unlock(lock, "4") == 0
    # A lower number leaves the mark at 4.
    assert unlock(lock, "1") == 0
    assert read(lock)["highest_used"] == "4"
    # The build after this one reads the lock that this one wrote.
    for _ in range(2):
        numbers = save(lock, PANEL)
        assert (numbers["LS1:14"], numbers["LS2:14"], numbers["LS3:14"]) == ("5", "2", "6")
    assert lock.read_text(encoding="utf-8").count("highest_used =") == 1


def test_a_freed_number_stays_unused_when_every_number_is_freed(lock: Path) -> None:
    for number in ("3", "1", "2"):
        assert unlock(lock, number) == 0
    assert read(lock)["numbers"] == {}
    numbers = save(lock, PANEL)
    assert (numbers["LS1:14"], numbers["LS2:14"], numbers["LS3:14"]) == ("4", "5", "6")


def test_a_number_that_the_build_never_derives_leaves_no_mark(lock: Path) -> None:
    lock.write_text('[numbers]\n"LS1:14" = "27A"\n', encoding="utf-8")
    assert unlock(lock, "27A") == 0
    assert read(lock) == {"numbers": {}}


@pytest.mark.parametrize("name", ["LS3:14", "R3:A1", "TB:1"])
def test_a_name_with_two_meanings_changes_nothing_and_each_command_frees_one(
    lock: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    before = lock.read_bytes()
    assert unlock(lock, name) == 1
    assert lock.read_bytes() == before
    out = capsys.readouterr().out
    assert f"{name} can mean 2 entries of the lock, so nothing changed." in out
    commands = printed(out)
    assert len(commands) == 2
    left = []
    for command in commands:
        lock.write_bytes(before)
        assert cli.main(command) == 0
        after = read(lock)
        left.append(len(after["numbers"]) + len(after["terminals"]))
    assert left == [4, 4]


def test_a_chain_is_freed_by_its_table_and_its_screw(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lock = tmp_path / "ferrule.lock"
    save(lock, CHAINED)
    text = lock.read_text(encoding="utf-8")
    assert read(lock)["chains"] == {"LS1:14": ["R1:A1", "R2:A1", "R3:A1"]}
    # The number has the same key, and a person wrote the chain on several lines.
    split = text.replace(
        '["R1:A1", "R2:A1", "R3:A1"]', '[ # by hand\n  "R1:A1",\n"R2:A1", "R3:A1"\n]'
    )
    lock.write_text(split, encoding="utf-8")
    assert unlock(lock, "LS1:14") == 1
    assert "can mean 2 entries" in capsys.readouterr().out
    assert unlock(lock, "LS1:14", "--table", "chains") == 0
    assert "The next build chains the wires by the rows." in capsys.readouterr().out
    assert lock.read_text(encoding="utf-8") == text.replace(
        '"LS1:14" = ["R1:A1", "R2:A1", "R3:A1"]\n', ""
    )


# `read_lock()` reads each of these line ends.
@pytest.mark.parametrize("end", ["\n", "\r\n", "\r\r\n", "\r"])
@pytest.mark.parametrize("mark", ["", "\ufeff"])
def test_every_other_byte_of_the_lock_stays(lock: Path, mark: str, end: str) -> None:
    text = (
        "# mine\n\n# long chains\n[chains]\n'LS1:14'  =  [\"R1:A1\"]   # long\n\n[numbers] # all\n"
        '  "LS1:14"="1" # first\n"LS2:14" = 2\n# two below\n\n\n"LS3:14" = "3"'
    )
    lock.write_bytes((mark + text).replace("\n", end).encode())
    assert unlock(lock, "1") == 0
    expected = text.replace('  "LS1:14"="1" # first\n', "").replace(
        "# long chains", 'highest_used = "1"\n\n# long chains'
    )
    assert lock.read_bytes() == (mark + expected).replace("\n", end).encode()
    # A second number changes only the mark's value and its own line.
    expected = expected.replace('used = "1"', "used  =  1 # kept")
    lock.write_bytes((mark + expected).replace("\n", end).encode())
    assert unlock(lock, "2") == 0
    expected = expected.replace('"LS2:14" = 2\n', "").replace("used  =  1 #", 'used  = "2" #')
    assert lock.read_bytes() == (mark + expected).replace("\n", end).encode()


def test_each_entry_of_tumblers_lock_leaves_alone(tmp_path: Path) -> None:
    path = tmp_path / "tumbler.py"
    # Without the numbers that its rows state, the lock holds the number of every point.
    text = re.sub(r'(?<=[\w\]])\("\d+"\)(?=.*:)', "", TUMBLER.read_text(encoding="utf-8"))
    path.write_text(text, encoding="utf-8")
    ferrule.write_lock(ferrule.build(ferrule.record(path)))
    text = (tmp_path / "ferrule.lock").read_text(encoding="utf-8")
    data = tomllib.loads(text)
    lines = text.splitlines()
    assert len(data["numbers"]) > 20
    assert data.pop("highest_used") == max(data["numbers"].values(), key=int)
    for table, entries in data.items():
        for key in entries:
            after = without_entry(text, table, key)
            assert after is not None, key
            kept = after.splitlines()
            (gone,) = [i for i in range(len(lines)) if lines[:i] + lines[i + 1 :] == kept]
            assert lines[gone].startswith(f'"{key}" = ')


@pytest.mark.parametrize("text", ['numbers = {"LS1:14" = "1"}\n', 'numbers."LS1:14" = "1"\n'])
def test_a_lock_that_the_command_cannot_edit_stays(
    lock: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    lock.write_text(text, encoding="utf-8")
    assert unlock(lock, "1") == 1
    assert lock.read_text(encoding="utf-8") == text
    assert "Write the numbers as a [numbers] header" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (
            ("9",),
            "The lock has 3 numbers, 2 terminals and 0 chains. The nearest names are 3, 2, 1.",
        ),
        (("r1:a1",), "The nearest names are R1:A1, "),
        (("LS1:15",), "The nearest names are LS1:14, "),
        (("P",), "panel.py:3 names this point P, so its wires get no number."),
        (("TB:3",), "TB:3 names no number, terminal or chain in the lock, so nothing changed."),
        (("R1:A1", "--table", "numbers"), "names no key in [numbers], so nothing changed."),
        (("1", "--table", "numbers"), "The lock has 3 numbers."),
    ],
)
def test_a_name_with_no_entry_changes_nothing(
    lock: Path, capsys: pytest.CaptureFixture[str], args: tuple[str, ...], expected: str
) -> None:
    before = lock.read_bytes()
    assert unlock(lock, *args) == 1
    assert lock.read_bytes() == before
    assert expected in capsys.readouterr().out


def test_a_number_in_a_row_comes_back_and_the_message_says_where(
    lock: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    panel = lock.with_name("panel.py")
    panel.write_text(PANEL.replace("wire(LS1)", 'wire(LS1("50"))'), encoding="utf-8")
    why = "panel.py:10 writes the number 50 on this point, so the next build uses it."
    before = lock.read_bytes()
    # The entry on the point has the number 1, so 50 doesn't mean it.
    assert unlock(lock, "50") == 1
    assert why in capsys.readouterr().out
    assert lock.read_bytes() == before
    assert unlock(lock, "LS1:14") == 0
    out = capsys.readouterr().out
    assert "Freed the number 1 at LS1:14." in out and why in out


def test_a_terminal_in_a_row_comes_back_and_the_message_says_where(
    lock: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    panel = lock.with_name("panel.py")
    panel.write_text(PANEL.replace("feed(TB.A)", "feed(TB[2])"), encoding="utf-8")
    why = "panel.py:12 names the terminal TB:2, so the next build uses it."
    assert unlock(lock, "TB:A LS3:14") == 0
    assert why in capsys.readouterr().out
    assert unlock(lock, "TB:2") == 1
    assert why in capsys.readouterr().out


def test_a_second_entry_on_the_point_names_it_next(
    lock: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = lock.read_text(encoding="utf-8")
    lock.write_text(text.replace("[numbers]\n", '[numbers]\n"R1:A1" = "9"\n'), encoding="utf-8")
    assert unlock(lock, "ONE") == 1
    assert unlock(lock, "9") == 0
    assert "The lock also has the number 1 at LS1:14, on the same point." in capsys.readouterr().out
    assert save(lock, PANEL)["LS1:14"] == "1"


def test_an_entry_that_the_drawing_lost_is_freed(
    lock: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = lock.read_text(encoding="utf-8")
    lock.write_text(text + '"TB:A X1:1" = "3"\n', encoding="utf-8")
    lock.write_text(
        lock.read_text(encoding="utf-8").replace("[numbers]\n", '[numbers]\n"X1:1" = "8"\n'),
        encoding="utf-8",
    )
    assert unlock(lock, "TB:3") == 0
    assert "The drawing has no such wire." in capsys.readouterr().out
    assert unlock(lock, "X1:1") == 0
    assert "The drawing has no wire at X1:1." in capsys.readouterr().out
    assert read(lock) == {"highest_used": "8", "numbers": NUMBERS, "terminals": TERMINALS}


def test_the_command_works_while_the_drawing_has_errors(lock: Path) -> None:
    panel = lock.with_name("panel.py")
    panel.write_text(PANEL.replace("load(R2)", "load(LS1)"), encoding="utf-8")
    assert cli.main(["check", str(panel)]) == 1
    assert unlock(lock, "R1:A1") == 0
    assert read(lock)["numbers"] == {"LS2:14": "2", "LS3:14": "3"}


@pytest.mark.parametrize(
    "text", ["with Sheet(:\n", PANEL + "missing\n", PANEL + "import sys\nsys.exit(3)\n"]
)
def test_the_command_works_on_the_lock_alone_when_the_drawing_does_not_run(
    lock: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    lock.with_name("panel.py").write_text(text, encoding="utf-8")
    before = lock.read_bytes()
    # Only the drawing can say what is on the point of a pin, and where the bank of a key ends.
    for name in ("LS1:14", "TB:1", "TB:A R3:A1"):
        assert unlock(lock, name) == 1
        out = capsys.readouterr().out
        assert "panel.py stopped with a Python error" in out
        assert f"{name} names no wire number in the lock, so nothing changed." in out
        assert lock.read_bytes() == before
    assert unlock(lock, "1") == 0
    assert unlock(lock, "TB:A R3:A1", "--table", "terminals") == 0
    assert 'Freed the terminal 1 of "TB:A R3:A1".' in capsys.readouterr().out
    assert unlock(lock, "LS2:14", "--table", "numbers") == 0
    assert read(lock) == {
        "highest_used": "3",
        "numbers": {"LS3:14": "3"},
        "terminals": {"TB:A LS3:14": "1"},
    }


@pytest.mark.parametrize(
    "text", ['[numbers]\n"LS1:14" = \n', '[numbers]\n"LS1:14" = "1"\n"LS2:14" = true\n']
)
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
    def meanwhile(file: Path) -> object:
        lock.write_text('[numbers]\n"LS1:14" = "7"\n', encoding="utf-8")
        return real(file)

    real = cli.record
    monkeypatch.setattr(cli, "record", meanwhile)
    assert unlock(lock, "1") == 1
    assert "changed meanwhile" in capsys.readouterr().out
    assert read(lock) == {"numbers": {"LS1:14": "7"}}


@pytest.mark.parametrize("value", ["true", '"27A"', "[1]", '"0"', '""'])
def test_a_mark_that_is_no_number_is_a_finding(lock: Path, value: str) -> None:
    lock.write_text(f"highest_used = {value}\n\n[numbers]\n", encoding="utf-8")
    built = ferrule.build(ferrule.record(lock.with_name("panel.py")))
    (error,) = built.errors
    assert (error.code, error.where.line) == ("lock-value", 1)
    assert not ferrule.write_lock(built)


@pytest.mark.parametrize("value", ['"40"', "40"])
def test_the_build_numbers_on_from_the_mark(lock: Path, value: str) -> None:
    lock.write_text(f"highest_used = {value}\n", encoding="utf-8")
    assert save(lock, PANEL)["LS1:14"] == "41"


def test_a_tag_that_starts_with_two_dashes(lock: Path, capsys: pytest.CaptureFixture[str]) -> None:
    save(lock, PANEL.replace('f"LS{n}"', 'f"--LS{n}"'))
    capsys.readouterr()
    assert unlock(lock, "--", "--LS3:14") == 1
    commands = printed(capsys.readouterr().out)
    assert [command[-1] for command in commands] == ["--LS3:14", "TB:A --LS3:14"]
    assert cli.main(commands[0]) == 0
    assert "--LS3:14" not in read(lock)["numbers"]


@pytest.mark.parametrize("sign", ['"', "$", "`"])
def test_a_hint_gives_no_command_that_a_shell_reads_as_other_text(lock: Path, sign: str) -> None:
    text = lock.read_text(encoding="utf-8")
    key = f"L{sign}S{sign}1:14"
    lock.write_text(text.replace("[numbers]\n", f"[numbers]\n'{key}' = \"99\"\n"), encoding="utf-8")
    built = ferrule.build(ferrule.record(lock.with_name("panel.py")))
    (stale,) = [f for f in built.findings if f.code == "lock-stale"]
    assert "ferrule unlock" not in stale.hint
    assert stale.hint.endswith(f'delete the entry "{key}"')


# Each entry of a terminal that the build can't use: the entry, a change of PANEL, the code of
# the finding and the start of its hint.
WRONG_TERMINALS = {
    "a terminal that the bank does not have": (
        ("TB:A R3:A1", "9"),
        None,
        "lock-terminal",
        "write a marking of the bank that still has room. Or, to let the build pick a terminal, ",
    ),
    "a terminal that .spare() marks": (
        ("TB:A R3:A1", "2"),
        ("T=Terminals(2))", "T=Terminals(2)).spare(2)"),
        "lock-terminal",
        ".spare() marks TB:2. To let the build pick another terminal, ",
    ),
    "a wire whose terminal a row names": (
        ("TB:A LS3:14", "1"),
        ("feed(TB.A)", "feed(TB[2])"),
        "lock-stale",
        "the build no longer picks this terminal, so ",
    ),
    "a wire that is gone": (
        ("TB:A LS9:14", "3"),
        None,
        "lock-stale",
        "if the row is gone, ",
    ),
    "a wire to a whole strip": (
        ("TB LS9:14", "3"),
        None,
        "lock-stale",
        "write TB[3] in the row, because a row names a terminal, and ",
    ),
}


@pytest.mark.parametrize("name", WRONG_TERMINALS)
def test_the_hint_about_a_terminal_in_the_lock_gives_a_command_that_works(
    lock: Path, name: str
) -> None:
    (key, terminal), change, code, hint = WRONG_TERMINALS[name]
    path = lock.with_name("panel.py")
    path.write_text(PANEL.replace(*change) if change else PANEL, encoding="utf-8")
    lock.write_text(f'[terminals]\n"{key}" = "{terminal}"\n', encoding="utf-8")
    (found,) = ferrule.build(ferrule.record(path)).findings
    assert found.code == code and found.hint.startswith(f"{hint}delete the entry with ")
    (command,) = printed(found.hint)
    assert cli.main(command) == 0
    assert read(lock)["terminals"] == {}
    assert ferrule.build(ferrule.record(path)).findings == []


def test_the_hint_keeps_the_number_of_a_wire_that_lost_the_pin_of_its_entry(lock: Path) -> None:
    """The entry of number 1 is under LS1:14. LS4 takes the place of LS1 on the wire to R1."""
    path = lock.with_name("panel.py")
    path.write_text(
        PANEL.replace("LS1, LS2, LS3 =", "LS4, LS2, LS3 =")
        .replace("in (1, 2, 3)]", "in (4, 2, 3)]", 1)
        .replace("wire(LS1)", "wire(LS4)"),
        encoding="utf-8",
    )
    lost = ferrule.build(ferrule.record(path))
    (stale,) = [f for f in lost.findings if f.code == "lock-stale"]
    assert stale.hint is not None
    assert stale.hint.startswith(
        "to keep the number, write another pin of its wire in place of LS1:14 (and delete the "
        "entry that a later build saved for the wire), or delete the entry"
    )
    # `ferrule build` prints the hint and saves the new number, so the user has both entries.
    ferrule.write_lock(lost)
    assert read(lock)["numbers"]["LS4:14"] == "4"
    assert unlock(lock, "--table", "numbers", "LS4:14") == 0
    text = lock.read_text(encoding="utf-8")
    lock.write_text(text.replace('"LS1:14"', '"R1:A1"'), encoding="utf-8")
    kept = ferrule.build(ferrule.record(path))
    assert kept.findings == []
    assert {str(pin): p.name for p in kept.points for pin in p.pins}["LS4:14"] == "1"


def test_a_hint_about_another_lock_gives_no_command(lock: Path) -> None:
    other = lock.with_name("other.lock")
    other.write_text('[numbers]\n"LS99:14" = "99"\n', encoding="utf-8")
    built = ferrule.build(ferrule.record(lock.with_name("panel.py")), lock=other)
    (stale,) = [f for f in built.findings if f.code == "lock-stale"]
    assert stale.hint.endswith('delete the entry "LS99:14"')


def test_a_tag_that_starts_with_a_dash(lock: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lock.unlink()
    save(lock, PANEL.replace('f"R{n}"', 'f"-R{n}"').replace('f"LS{n}"', 'f"-LS{n}"'))
    before = lock.read_bytes()
    assert unlock(lock, "-R1:A1") == 0
    assert "-LS1:14" not in read(lock)["numbers"]
    lock.write_bytes(before)
    assert unlock(lock, "--", "-R1:A1") == 0
    lock.write_bytes(before)
    capsys.readouterr()
    assert unlock(lock, "-LS3:14") == 1
    commands = printed(capsys.readouterr().out)
    assert [command[-1] for command in commands] == ["-LS3:14", "TB:A -LS3:14"]
    for command in commands:
        lock.write_bytes(before)
        assert cli.main(command) == 0
        assert lock.read_bytes() != before


@pytest.mark.parametrize(
    ("entry", "row", "code"),
    [
        ('"R9:A1" = "9"', "wire(LS1)", "lock-stale"),
        ('"LS1:14" = "9"', 'wire(LS1("50"))', "lock-renumbered"),
        ('"R1:A2" = "9"', "wire(LS1)", "lock-contradicts"),
        ('"LS1:14" = "9"\n"R1:A1" = "8"', "wire(LS1)", "two-numbers"),
    ],
)
def test_the_command_in_a_hint_clears_its_finding(
    tmp_path: Path, entry: str, row: str, code: str
) -> None:
    path, lock = tmp_path / "panel.py", tmp_path / "ferrule.lock"
    text = f"[numbers]\n{entry}\n"
    lock.write_text(text, encoding="utf-8")
    built = build_and_write(path, rows(1, 2).replace("wire(LS1)", row))
    (found,) = [f for f in built.findings if f.code == code]
    commands = printed(found.hint)
    assert commands
    for command in commands:
        lock.write_text(text, encoding="utf-8")
        assert cli.main(command) == 0
        again = ferrule.build(ferrule.record(path))
        assert code not in {f.code for f in again.findings}
        # The number is not used again, though the drawing has no higher one.
        freed = int(tomllib.loads(lock.read_text(encoding="utf-8"))["highest_used"])
        new = [int(number) for number in ferrule.new_numbers(again).values()]
        assert new and min(new) > freed
