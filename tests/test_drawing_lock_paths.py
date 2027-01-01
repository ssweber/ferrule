"""Each drawing has its own lock, and a lock without a drawing gets a hint and nothing more."""

from __future__ import annotations

import os
import shutil
import tomllib
from pathlib import Path

import pytest

import ferrule
from ferrule import cli
from ferrule.lock import other_locks

HEAD = """from ferrule import *
from ferrule.hardware.generic import *
Project("Test drawing")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
"""


HINT = "if it is the lock of {name}.py, rename it to {name}.ferrule.lock"


def drawing(path: Path, switch: int = 1, relay: int | None = None, more: str = "") -> Path:
    relay = switch if relay is None else relay
    path.write_text(
        HEAD
        + f"""    LS{switch} = LimitSwitch("LS{switch}")
    R{relay} = ControlRelay("R{relay}").spare("contact")
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS{switch}.no): load(R{relay})
{more}""",
        encoding="utf-8",
    )
    return path


def lock_for(path: Path) -> Path:
    return path.with_suffix(".ferrule.lock")


def legacy(path: Path, number: str = "27") -> Path:
    path.write_text(
        f'version = 2\nhighest_used = "{number}"\n\n[wires]\n'
        f'"LS1:14 > R1:A1" = "{number}"\n'
        '"P > LS1:13" = "P"\n"N > R1:A2" = "N"\n',
        encoding="utf-8",
    )
    return path


def number(path: Path, start: str = "LS1:14", end: str = "R1:A1") -> str:
    return tomllib.loads(path.read_text(encoding="utf-8"))["wires"][f"{start} > {end}"]


def wire_number(built: ferrule.BuiltProject) -> str:
    return next(str(w.number) for w in built.wires if str(w.start) == "LS1:14")


def files(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}


def command(name: str, file: Path, *args: str) -> int:
    options = [] if name == "unlock" else ["--concise"]
    return cli.main([name, *options, str(file), *args])


def test_a_second_drawing_cannot_erase_the_first(tmp_path: Path) -> None:
    pump = drawing(tmp_path / "pump.py")
    motor = drawing(tmp_path / "motor.py", 2)
    assert command("lock", pump) == 0
    before = lock_for(pump).read_bytes()
    assert command("lock", motor) == 0
    assert lock_for(pump).read_bytes() == before
    assert number(lock_for(pump)) == "1"
    assert number(lock_for(motor), "LS2:14", "R2:A1") == "1"
    assert not (tmp_path / "ferrule.lock").exists()
    assert command("build", pump) == 0
    assert command("check", motor) == 0
    assert lock_for(pump).read_bytes() == before


def test_a_normal_edit_to_one_drawing_keeps_its_number(tmp_path: Path) -> None:
    pump = drawing(tmp_path / "pump.py")
    motor = drawing(tmp_path / "motor.py", 2)
    assert command("lock", pump) == 0
    assert command("lock", motor) == 0
    before = lock_for(motor).read_bytes()
    drawing(pump, relay=2)
    assert command("lock", pump) == 0
    assert number(lock_for(pump), "LS1:14", "R2:A1") == "1"
    assert lock_for(motor).read_bytes() == before


def test_named_lock_wins_and_unlock_changes_only_that_file(tmp_path: Path) -> None:
    pump = drawing(tmp_path / "pump.py")
    motor = drawing(tmp_path / "motor.py", 2)
    a, b = legacy(lock_for(pump)), legacy(lock_for(motor), "81")
    old = legacy(tmp_path / "ferrule.lock", "92")
    orphan = legacy(tmp_path / "gone.ferrule.lock", "43")
    before = b.read_bytes(), old.read_bytes(), orphan.read_bytes()
    assert not other_locks(pump)
    assert command("unlock", pump, "27") == 0
    assert "LS1:14 > R1:A1" not in tomllib.loads(a.read_text())["wires"]
    assert tomllib.loads(a.read_text())["highest_used"] == "27"
    assert (b.read_bytes(), old.read_bytes(), orphan.read_bytes()) == before


def test_explicit_lock_is_not_a_default_lookup(tmp_path: Path) -> None:
    pump = drawing(tmp_path / "pump.py")
    drawing(tmp_path / "other.py")
    old = legacy(tmp_path / "ferrule.lock")
    a = legacy(lock_for(pump), "31")
    custom = legacy(tmp_path / "special.lock", "47")
    before = files(tmp_path)
    built = ferrule.build(ferrule.record(pump), lock=custom)
    assert wire_number(built) == "47"
    assert not ferrule.write_lock(built, custom)
    a.unlink()
    after = files(tmp_path)
    assert ferrule.build(ferrule.record(pump), lock=custom).lock_text == custom.read_text()
    absent = tmp_path / "missing.lock"
    explicit = ferrule.build(ferrule.record(pump), lock=absent)
    assert not any(f.code == "lock-orphan" for f in explicit.findings)
    assert wire_number(explicit) == "1"
    assert not absent.exists()
    assert files(tmp_path) == after
    assert old.read_bytes() == before[old.name]


def test_a_renamed_drawing_gets_a_new_lock_and_a_hint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    motor = drawing(tmp_path / "motor.py")
    left = legacy(tmp_path / "pump.ferrule.lock"), legacy(tmp_path / "ferrule.lock", "42")
    before = files(tmp_path)
    found = [x for x in ferrule.build(ferrule.record(motor)).findings if x.code == "lock-orphan"]
    assert [(x.level, x.problem, x.hint) for x in found] == [
        ("info", f"{name} has no drawing.", HINT.format(name="motor"))
        for name in ("ferrule.lock", "pump.ferrule.lock")
    ]
    assert cli.main(["check", "--strict", str(motor)]) == 0
    assert command("build", motor) == 0
    assert (tmp_path / "motor.wires.csv").read_text().startswith("DRAFT: ")
    assert not lock_for(motor).exists()
    capsys.readouterr()
    assert cli.main(["lock", str(motor)]) == 0
    assert HINT.format(name="motor") in capsys.readouterr().out
    assert number(lock_for(motor)) == "1"
    assert all((tmp_path / name).read_bytes() == text for name, text in before.items())
    assert not other_locks(motor)
    # The hint still works after the new lock is there.
    left[0].replace(lock_for(motor))
    assert command("lock", motor) == 0
    assert number(lock_for(motor)) == "27"


def test_a_lock_of_0_1_0_keeps_its_numbers_under_the_new_name(tmp_path: Path) -> None:
    pump = drawing(tmp_path / "pump.py")
    old = tmp_path / "ferrule.lock"
    old.write_text(
        '[numbers]\n"27" = ["LS1:14", "R1:A1"]\n[removed]\n"91" = ["LS9:14", "R9:A1"]\n',
        encoding="utf-8",
    )
    assert other_locks(pump)
    old.rename(lock_for(pump))
    assert command("lock", pump) == 0
    assert number(lock_for(pump)) == "27"
    assert tomllib.loads(lock_for(pump).read_text())["highest_used"] == "91"


@pytest.mark.parametrize("text", [b"", b"not TOML", b"# \xff", b"version = 9"])
def test_the_hint_reads_nothing_of_the_other_lock(tmp_path: Path, text: bytes) -> None:
    pump = drawing(tmp_path / "pump.py")
    (tmp_path / "ferrule.lock").write_bytes(text)
    assert len(other_locks(pump)) == 1
    assert command("lock", pump) == 0
    assert (tmp_path / "ferrule.lock").read_bytes() == text


def test_copy_only_drawing_starts_new_lock_and_copy_both_keeps_numbers(tmp_path: Path) -> None:
    pump = drawing(tmp_path / "pump.py")
    source = legacy(lock_for(pump))
    before = source.read_bytes()
    motor = tmp_path / "motor.py"
    shutil.copyfile(pump, motor)
    assert command("lock", motor) == 0
    assert number(lock_for(motor)) == "1"
    copy_folder = tmp_path / "copy"
    copy_folder.mkdir()
    new_pump = copy_folder / pump.name
    shutil.copyfile(pump, new_pump)
    shutil.copyfile(source, lock_for(new_pump))
    assert wire_number(ferrule.build(ferrule.record(new_pump))) == "27"
    assert source.read_bytes() == before


def test_helper_and_other_lock_formats_are_not_orphans(tmp_path: Path) -> None:
    motor = drawing(tmp_path / "motor.py")
    (tmp_path / "helper.py").write_text("VALUE=123\n", encoding="utf-8")
    motor.write_text(
        "import helper\nassert helper.VALUE == 123\n" + motor.read_text(), encoding="utf-8"
    )
    samples = {
        "uv.lock": b'version = 1\n[[package]]\nname = "example"\n',
        "poetry.lock": b'[[package]]\nname = "example"\n[metadata]\nlock-version = "2.1"\n',
        "other.lock": b"\x00\xff\xfe",
        "empty.lock": b"",
    }
    for name, data in samples.items():
        (tmp_path / name).write_bytes(data)
    before = files(tmp_path)
    assert not other_locks(motor)
    assert command("lock", motor) == 0
    assert number(lock_for(motor)) == "1"
    assert all((tmp_path / name).read_bytes() == value for name, value in before.items())


def test_space_accent_and_dots_in_drawing_name(tmp_path: Path) -> None:
    path = drawing(tmp_path / "Pümp one.v2.py")
    assert command("lock", path) == 0
    assert number(tmp_path / "Pümp one.v2.ferrule.lock") == "1"


@pytest.mark.parametrize("operation", ["lock", "unlock"])
def test_a_write_that_fails_leaves_the_old_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    pump = drawing(tmp_path / "pump.py", relay=2)
    legacy(lock_for(pump))
    before = files(tmp_path)
    actual_write = Path.write_bytes

    def half(path: Path, data: bytes) -> int:
        actual_write(path, data[: len(data) // 2])
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "write_bytes", half)
    with pytest.raises(OSError, match="No space"):
        command(operation, pump, *(["27"] if operation == "unlock" else []))
    assert files(tmp_path) == before


def test_a_read_only_lock_stays(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pump = drawing(tmp_path / "pump.py", relay=2)
    lock = legacy(lock_for(pump))
    lock.chmod(0o444)
    before = files(tmp_path)
    if os.access(lock, os.W_OK):
        pytest.skip("this user can write a read-only file")
    assert command("lock", pump) == 1
    assert "so ferrule wrote no file." in capsys.readouterr().out
    assert files(tmp_path) == before
    lock.chmod(0o644)


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such file modes, and asks for a right")
def test_a_lock_keeps_its_link_and_its_file_mode(tmp_path: Path) -> None:
    pump = drawing(tmp_path / "pump.py", relay=2)
    (tmp_path / "shared").mkdir()
    real = legacy(tmp_path / "shared" / "real.lock")
    real.chmod(0o660)
    lock_for(pump).symlink_to(real)
    assert command("lock", pump) == 0
    assert lock_for(pump).is_symlink()
    assert number(real, "LS1:14", "R2:A1") == "27"
    assert real.stat().st_mode & 0o777 == 0o660


def test_a_write_leaves_the_temporary_file_of_another_run(tmp_path: Path) -> None:
    pump = drawing(tmp_path / "pump.py")
    other = tmp_path / "pump.ferrule.lock.tmp"
    other.write_text("half a lock", encoding="utf-8")
    assert command("lock", pump) == 0
    assert other.read_text(encoding="utf-8") == "half a lock"
    assert [path.name for path in tmp_path.glob("*.tmp")] == [other.name]


def test_explicit_write_updates_only_the_selected_lock(tmp_path: Path) -> None:
    pump = drawing(tmp_path / "pump.py", relay=2)
    old = legacy(tmp_path / "ferrule.lock", "31")
    custom = legacy(tmp_path / "special.lock", "47")
    orphan = legacy(tmp_path / "gone.ferrule.lock", "81")
    before = files(tmp_path)
    built = ferrule.build(ferrule.record(pump), lock=custom)
    assert ferrule.write_lock(built, custom)
    assert number(custom, "LS1:14", "R2:A1") == "47"
    assert not lock_for(pump).exists()
    assert old.read_bytes() == before[old.name]
    assert orphan.read_bytes() == before[orphan.name]
    assert pump.read_bytes() == before[pump.name]
