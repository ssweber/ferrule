"""A drawing in a package: a folder with an `__init__.py`, as Python and pytest see it."""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_record import DEVICE, SHEET, write

import ferrule
from ferrule import Panel
from ferrule.cli import main
from ferrule.context import _active

DEVICES = """\
from ferrule import *
from ferrule.hardware.generic import PilotLight, Pushbutton
with Location("Panel"):
    X, N = Rail.supply("X", neutral="N", volts="120vac")
    lamp, button = PilotLight("PL1"), Pushbutton("PB1", contacts="NO")
"""
ROWS = 'with Sheet("One"), power(X, ret=N), wire(button): load(lamp)\n'
LINE = 'from ferrule import *\nfrom .devices import *\ndrawing = Project("Line")\n' + ROWS

FILES = {"__init__": "", "devices": DEVICES, "line": LINE}
# The files of each drawing. The name of a file is its path in the folder of the test.
PACKAGES = {
    "a relative import": {"plant/devices": DEVICES, "plant/line": LINE},
    "an absolute import": {
        "plant/devices": DEVICES,
        "plant/line": LINE.replace(".devices", "plant.devices"),
    },
    "a package in a package": {
        "plant/x/__init__": "",
        "plant/devices": DEVICES,
        "plant/x/line": LINE.replace(".devices", "..devices"),
    },
    "both kinds of import run a file once": {
        "plant/devices": DEVICES,
        "plant/rows": "from ferrule import *\nfrom plant.devices import *\n" + ROWS,
        "plant/line": "from ferrule import *\nfrom .devices import *\nfrom . import rows\n",
    },
    "the package declares the devices": {
        "plant/__init__": DEVICES,
        "plant/line": LINE.replace("from .devices", "from ."),
    },
    "the package imports the drawing": {
        "plant/__init__": "from .line import drawing\n",
        "plant/devices": DEVICES,
        "plant/line": LINE,
    },
    "the package imports the drawing too early, and goes on": {
        "plant/__init__": "try:\n    from .line import drawing\nexcept ImportError: ...\nLATE = 1\n",
        "plant/devices": DEVICES,
        "plant/line": "from plant import LATE\n" + LINE,
    },
    "the drawing is the package": {"plant/__init__": LINE, "plant/devices": DEVICES},
    "a package in a folder with no __init__.py": {
        "src/plant/devices": DEVICES,
        "src/plant/__init__": "",
        "src/plant/line": LINE,
    },
}


def package(folder: Path, name: str) -> Path:
    """Write the files of `PACKAGES[name]` in *folder*, and return the path of the drawing."""
    files = {"plant/__init__": "", **PACKAGES[name]}
    write(folder, files)
    return folder / f"{[*PACKAGES[name]][-1 if name != 'the drawing is the package' else 0]}.py"


@pytest.mark.parametrize("command", ["check", "build", "lock"])
@pytest.mark.parametrize("name", PACKAGES)
def test_a_drawing_in_a_package_builds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, command: str
) -> None:
    file = package(tmp_path, name)
    before, path, finders = dict(sys.modules), list(sys.path), list(sys.meta_path)
    for _ in range(2):
        assert main([command, "--strict", str(file)]) == 0, capsys.readouterr().out
        assert not [x for x in sys.modules if x.partition(".")[0] in ("plant", "line")]
        assert {x: sys.modules.get(x) for x in before} == before
        assert (sys.path, sys.meta_path) == (path, finders)
    project = ferrule.record(file)
    assert [x.tag for x in project.devices] == ["PL1", "PB1"]
    assert [x.title for x in project.sheets] == ["One"]


def test_a_source_replaces_the_text_of_a_drawing_in_a_package(tmp_path: Path) -> None:
    source = LINE.replace('"One"', '"Two"')
    for name in ("a relative import", "the drawing is the package"):
        project = ferrule.record(package(tmp_path / name, name), source=source)
        assert [x.title for x in project.sheets] == ["Two"]
    # Python reads the file itself when the package imports it.
    file = package(tmp_path / "b", "the package imports the drawing")
    with pytest.raises(ValueError, match=r"^An __init__\.py around line\.py imports it, so drop"):
        ferrule.record(file, source=source)


@pytest.mark.parametrize("folder", ["", "plant/"])
def test_a_drawing_can_record_one_that_imports_a_file_with_its_own_name(
    tmp_path: Path, folder: str
) -> None:
    dot = "." if folder else ""
    write(tmp_path / "b", {f"{folder}line": DEVICES.replace("PL1", "B")})
    other = (
        write(
            tmp_path / "b",
            {f"{folder}other": f"from ferrule import *\nfrom {dot}line import *\n" + ROWS},
        ).parent
        / f"{folder}other.py"
    )
    text = f"import ferrule\ninner = ferrule.record({str(other)!r})\n" + DEVICES + ROWS
    text += "for x in inner.devices:\n    with Sheet(x.tag): ...\n"
    write(tmp_path / "a", {f"{folder}line": text})
    if folder:
        for x in "ab":
            write(tmp_path / x, {"plant/__init__": ""})
    project = ferrule.record(tmp_path / "a" / f"{folder}line.py")
    assert [x.title for x in project.sheets] == ["One", "B", "PB1"]


@pytest.mark.parametrize("folder", ["src", "site-packages"])
def test_two_packages_with_one_name_are_two_drawings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, folder: str
) -> None:
    names = ("pump", "valve")
    files = {
        f"{x}/{folder}/plant/{y}": z.replace("PL1", x) for x in names for y, z in FILES.items()
    }
    write(tmp_path, files)
    monkeypatch.syspath_prepend(tmp_path / "pump" / folder)
    token = _active.set(ferrule.RecordedProject("outside"))
    try:
        plant = importlib.import_module("plant")
        importlib.import_module("plant.line")
        loaded, inside = dict(sys.modules), dict(vars(plant))
        for x in names * 2:
            project = ferrule.record(tmp_path / x / folder / "plant/line.py")
            assert [d.tag for d in project.devices] == [x, "PB1"]
            assert sys.modules == loaded
            assert vars(plant) == inside
    finally:
        _active.reset(token)
        for name in ("plant.line", "plant.devices", "plant"):
            sys.modules.pop(name, None)


def test_a_hint_has_the_names_of_a_relative_star_import(tmp_path: Path) -> None:
    for start, name in ((".", "a relative import"), ("..", "a package in a package")):
        file = package(tmp_path / name, name)
        source = f"from ferrule import *\nfrom {start}devices import *\n"
        names = ferrule.record(file, source=source).names(str(file))
        assert {"lamp", "button"} <= {*names.bound.values()}


@pytest.mark.parametrize("broken", ["plant/__init__", "plant/devices", "plant/line"])
def test_an_error_in_a_package_leaves_the_modules_and_the_path_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, broken: str
) -> None:
    file = package(tmp_path, "a relative import")
    monkeypatch.syspath_prepend(tmp_path)
    token = _active.set(ferrule.RecordedProject("outside"))
    try:
        loaded = importlib.import_module("plant.line")
        (tmp_path / f"{broken}.py").write_text('raise RuntimeError("broken")\n', encoding="utf-8")
        before, path, finders = dict(sys.modules), list(sys.path), list(sys.meta_path)
        plant = dict(vars(before["plant"]))
        with pytest.raises(RuntimeError, match="broken"):
            ferrule.record(file)
        assert sys.modules == before
        assert vars(before["plant"]) == plant
        assert before["plant.line"] is loaded
        assert (sys.path, sys.meta_path) == (path, finders)
    finally:
        _active.reset(token)
        for name in ("plant.line", "plant.devices", "plant"):
            sys.modules.pop(name, None)


def test_an_early_error_leaves_no_installed_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = package(tmp_path / "site-packages", "a relative import")
    (file.parent / "devices.py").write_text('raise RuntimeError("broken")\n', encoding="utf-8")
    before = dict(sys.modules)
    with pytest.raises(RuntimeError, match="broken"):
        ferrule.record(file)
    assert sys.modules == before


def test_a_file_of_the_package_has_to_be_imported_by_its_full_name(tmp_path: Path) -> None:
    """Python doesn't look in the folder of a package for `import devices`."""
    file = package(tmp_path, "a relative import")
    text = LINE.replace(".devices", "devices")
    with pytest.raises(ModuleNotFoundError) as error:
        ferrule.record(file, source=text)
    assert error.value.__notes__ == [
        "The folder plant has an __init__.py, so it is a package. Import plant.devices, for "
        "example with `from .devices import *`"
    ]
    with pytest.raises(ModuleNotFoundError) as error:
        ferrule.record(file, source="import no_such_file\n")
    assert not hasattr(error.value, "__notes__")


@pytest.mark.parametrize("folder", ["my-plant", "plant"])
def test_a_drawing_that_python_can_not_import_as_a_part_of_a_package_runs_alone(
    tmp_path: Path, folder: str
) -> None:
    """Python can't import a folder called my-plant, or a file called line.v2.py."""
    flat = LINE.replace(".devices", "devices")
    name = "line" if folder == "my-plant" else "line.v2"
    files = {"__init__": SHEET, "devices": DEVICES, "line": DEVICE + SHEET, name: flat}
    write(tmp_path / folder, files)
    project = ferrule.record(tmp_path / folder / f"{name}.py")
    assert [x.title for x in project.sheets] == ["One"]
    assert [x.tag for x in project.devices] == ["PL1", "PB1"]


def test_a_message_of_a_panel_has_the_full_name_of_the_drawing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(tmp_path, {f"{x}/plant/{y}": z for x in "ab" for y, z in FILES.items()})
    monkeypatch.syspath_prepend(tmp_path)
    try:
        line, other = (importlib.import_module(f"{x}.plant.line") for x in "ab")
        with pytest.raises(
            ValueError, match=r"is not in line\.py\. Import the device from plant\.line, or move"
        ):
            Panel(line.drawing).flip(other.button)
    finally:
        for name in [x for x in sys.modules if x.partition(".")[0] in ("a", "b")]:
            del sys.modules[name]


TEST = """\
from ferrule import Panel
from plant.{0}.line import button, drawing, lamp
def test_{0}():
    assert drawing.name == "{0}"
    for _ in range(2):
        with Panel(drawing) as panel:
            assert not panel.on(lamp)
            panel.flip(button)
            assert panel.on(lamp)
            assert [x.tag for x in panel.loads()] == ["{0}"]
"""


@pytest.mark.parametrize("mode", ["prepend", "importlib"])
def test_two_drawings_with_one_file_name_in_one_pytest_run(tmp_path: Path, mode: str) -> None:
    files = {"plant/__init__": ""}
    for x in "ab":
        files |= {
            f"plant/{x}/__init__": "",
            f"plant/{x}/devices": DEVICES.replace("PL1", x),
            f"plant/{x}/line": LINE.replace('"Line"', f'"{x}"'),
            f"plant/{x}/test_line": TEST.format(x),
        }
    write(tmp_path, files)
    for x in "ab":
        project = ferrule.record(tmp_path / f"plant/{x}/line.py")
        assert (project.name, project.devices[0].tag) == (x, x)
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", f"--import-mode={mode}"],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(tmp_path)} if mode == "importlib" else None,
        capture_output=True,
        text=True,
    )
    assert "= 2 passed in " in run.stdout, run.stdout
