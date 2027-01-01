"""A lock belongs to one drawing, and an orphan cannot silently lose its numbers."""

from __future__ import annotations

import json
import shutil
import tomllib
from pathlib import Path

import pytest

import ferrule
from ferrule import cli
from ferrule import lock as lock_module
from ferrule.lock import LockChanged

HEAD = """from ferrule import *
from ferrule.hardware.generic import *
Project("Test drawing")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main"):
"""


def drawing(path: Path, switch: int = 1, relay: int | None = None) -> Path:
    relay = switch if relay is None else relay
    path.write_text(
        HEAD
        + f"""    LS{switch} = LimitSwitch("LS{switch}")
    R{relay} = ControlRelay("R{relay}").spare("contact")
with Sheet("S"):
    with power(P, ret=N):
        with wire(LS{switch}.no): load(R{relay})
""",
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


def assert_advice(out: str, old: Path, named: Path) -> None:
    assert f"{old.name} has no drawing" in out
    assert named.name in out
    assert "Rename" in out and "delete" in out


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
    assert not lock_module.orphan_findings(pump)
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


@pytest.mark.parametrize("operation", ["lock", "unlock"])
@pytest.mark.parametrize("sibling", [False, True])
def test_shared_legacy_lock_never_changes_without_manual_rename(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], operation: str, sibling: bool
) -> None:
    pump = drawing(tmp_path / "pump.py")
    if sibling:
        drawing(tmp_path / "copy.py")
    old = legacy(tmp_path / "ferrule.lock")
    before = files(tmp_path)
    args = ("27",) if operation == "unlock" else ()
    assert command(operation, pump, *args) == 1
    assert_advice(capsys.readouterr().out, old, lock_for(pump))
    assert files(tmp_path) == before


def test_check_and_build_warn_but_do_not_guess_or_write_a_lock(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pump = drawing(tmp_path / "pump.py")
    old = legacy(tmp_path / "ferrule.lock")
    before = files(tmp_path)
    assert cli.main(["check", "--json", str(pump)]) == 0
    findings = json.loads(capsys.readouterr().out)
    found = next(f for f in findings if f["code"] == "lock-orphan")
    assert found["level"] == "warning"
    assert_advice(found["problem"], old, lock_for(pump))
    assert files(tmp_path) == before
    assert cli.main(["check", "--strict", "--concise", str(pump)]) == 1
    capsys.readouterr()
    assert command("build", pump) == 0
    assert_advice(capsys.readouterr().out, old, lock_for(pump))
    assert (tmp_path / "pump.wires.csv").read_text().startswith("DRAFT: ")
    assert not lock_for(pump).exists()
    assert old.read_bytes() == before[old.name]
    before_lock = files(tmp_path)
    assert command("lock", pump) == 1
    assert files(tmp_path) == before_lock
    built = ferrule.build(ferrule.record(pump))
    assert wire_number(built) == "1"
    with pytest.raises(LockChanged, match="ferrule.lock"):
        ferrule.write_lock(built)
    assert files(tmp_path) == before_lock


def test_lock_refuses_before_running_the_drawing(tmp_path: Path) -> None:
    pump = tmp_path / "pump.py"
    pump.write_text("raise AssertionError('must not run')\n", encoding="utf-8")
    legacy(tmp_path / "ferrule.lock")
    before = files(tmp_path)
    assert command("lock", pump) == 1
    assert files(tmp_path) == before


def test_manual_rename_keeps_numbers_even_in_old_format(tmp_path: Path) -> None:
    pump = drawing(tmp_path / "pump.py")
    old = tmp_path / "ferrule.lock"
    old.write_text(
        '[numbers]\n"27" = ["LS1:14", "R1:A1"]\n[removed]\n"91" = ["LS9:14", "R9:A1"]\n',
        encoding="utf-8",
    )
    before = old.read_bytes()
    assert command("lock", pump) == 1
    assert old.read_bytes() == before
    assert not lock_for(pump).exists()
    old.rename(lock_for(pump))
    assert command("lock", pump) == 0
    assert number(lock_for(pump)) == "27"
    assert tomllib.loads(lock_for(pump).read_text())["highest_used"] == "91"
    assert not old.exists()


def test_rename_only_warns_about_the_orphan_and_ignores_stale_legacy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pump = drawing(tmp_path / "pump.py")
    orphan = legacy(lock_for(pump), "42")
    old = legacy(tmp_path / "ferrule.lock")
    motor = pump.rename(tmp_path / "motor.py")
    before = files(tmp_path)
    for operation in ("lock", "unlock"):
        capsys.readouterr()
        args = ("42",) if operation == "unlock" else ()
        assert command(operation, motor, *args) == 1
        output = capsys.readouterr().out
        assert_advice(output, old, lock_for(motor))
        assert_advice(output, orphan, lock_for(motor))
        assert files(tmp_path) == before
    built = ferrule.build(ferrule.record(motor))
    assert wire_number(built) == "1"
    assert {Path(f.where.file).name for f in built.findings if f.code == "lock-orphan"} == {
        old.name,
        orphan.name,
    }
    assert wire_number(ferrule.build(ferrule.record(motor), lock=orphan)) == "42"


def test_orphan_without_old_shared_lock_refuses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    motor = drawing(tmp_path / "motor.py")
    orphan = legacy(tmp_path / "pump.ferrule.lock", "42")
    before = files(tmp_path)
    assert command("lock", motor) == 1
    assert_advice(capsys.readouterr().out, orphan, lock_for(motor))
    assert files(tmp_path) == before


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
    assert not lock_module.orphan_findings(motor)
    assert command("lock", motor) == 0
    assert number(lock_for(motor)) == "1"
    assert all((tmp_path / name).read_bytes() == value for name, value in before.items())


def test_orphan_created_after_build_cannot_be_ignored(tmp_path: Path) -> None:
    pump = drawing(tmp_path / "pump.py")
    built = ferrule.build(ferrule.record(pump))
    legacy(tmp_path / "orphan.ferrule.lock")
    before = files(tmp_path)
    with pytest.raises(LockChanged, match="orphan.ferrule.lock"):
        ferrule.write_lock(built)
    assert files(tmp_path) == before


def test_orphan_created_during_cli_record_blocks_outputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pump = drawing(tmp_path / "pump.py")
    actual_record = cli._record

    def changed(file: Path) -> ferrule.RecordedProject:
        project = actual_record(file)
        legacy(tmp_path / "orphan.ferrule.lock")
        return project

    monkeypatch.setattr(cli, "_record", changed)
    assert command("lock", pump) == 1
    assert set(files(tmp_path)) == {"pump.py", "orphan.ferrule.lock"}


def test_case_uses_the_filesystems_own_comparison(tmp_path: Path) -> None:
    pump = drawing(tmp_path / "pump.py")
    other_case = legacy(tmp_path / "Pump.ferrule.lock")
    if lock_for(pump).exists():
        assert not lock_module.orphan_findings(pump)
        assert wire_number(ferrule.build(ferrule.record(pump))) == "27"
    else:
        assert {Path(f.where.file).name for f in lock_module.orphan_findings(pump)} == {
            other_case.name
        }
        assert command("lock", pump) == 1
        assert not lock_for(pump).exists()


def test_space_accent_and_dots_in_drawing_name(tmp_path: Path) -> None:
    path = drawing(tmp_path / "Pümp one.v2.py")
    assert command("lock", path) == 0
    assert number(tmp_path / "Pümp one.v2.ferrule.lock") == "1"


def test_orphan_warning_does_not_read_the_orphan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pump = drawing(tmp_path / "pump.py")
    old = tmp_path / "ferrule.lock"
    old.write_bytes(b"not even TOML\xff")
    named = lock_for(pump)
    actual_read = Path.read_text

    def read(path: Path, encoding: str | None = None, errors: str | None = None) -> str:
        assert path != old, "an orphan must not be read"
        return actual_read(path, encoding=encoding, errors=errors)

    monkeypatch.setattr(Path, "read_text", read)
    built = ferrule.build(ferrule.record(pump))
    assert any(f.code == "lock-orphan" for f in built.findings)
    assert command("lock", pump) == 1
    assert old.read_bytes() == b"not even TOML\xff"
    assert not named.exists()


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
