"""Recording Tumbler, and the mistakes that the recorder leaves out of a record."""

from __future__ import annotations

import dataclasses
import gc
import importlib
import sys
import typing
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, TypeVar, assert_type

import pytest
from refused import class_mistake, refused
from test_build import caret_text

import ferrule
from ferrule.context import _active
from ferrule.device import ContactRef, Device, Each, Ref
from ferrule.grid.page import package
from ferrule.hardware.generic import Breaker, Contactor
from ferrule.parts import Attach, Contact, Joins, Jumper, Load, Pin
from ferrule.project import Element, Endpoint, PowerBlock, WireBlock

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"


def edit(line: int, old: str, new: str) -> str:
    lines = TUMBLER.read_text(encoding="utf-8").splitlines(keepends=True)
    assert old in lines[line - 1], f"tumbler.py:{line} no longer holds {old!r}"
    lines[line - 1] = lines[line - 1].replace(old, new, 1)
    return "".join(lines)


def elements(block: WireBlock) -> list[Element]:
    assert all(isinstance(e, Element) for e in block.header)
    return [e for e in block.header if isinstance(e, Element)]


T = TypeVar("T")


def child(block: Any, index: int, kind: type[T]) -> T:
    item = block.body[index]
    assert isinstance(item, kind)
    return item


@pytest.fixture(scope="module")
def tumbler() -> ferrule.RecordedProject:
    return ferrule.record(TUMBLER)


def test_tumbler_records_without_findings(tumbler: ferrule.RecordedProject) -> None:
    assert [str(f) for f in tumbler.findings] == []


def test_tumbler_declarations(tumbler: ferrule.RecordedProject) -> None:
    assert [loc.name for loc in tumbler.locations] == ["MainPanel", "HMIPanel", "Tumbler"]
    assert [r.name for r in tumbler.rails] == ["L1", "L2", "L3", "PE"]
    # 28 declarations, and the four relays that R5-8's part class mounts.
    assert len(tumbler.devices) == 32
    untagged = [d for d in tumbler.devices if not d.tagged]
    # The cable of the terminal module has the tag of the module.
    assert [(d.type, d.tag, d.included_with) for d in untagged] == [
        ("ZL_C0_CBL20", "ZL1", None),
        *[("RB105_DE", "R5-8", tumbler.device("R5-8"))] * 4,
    ]
    assert [(s.tag, s.location.name) for s in tumbler.strips] == [
        ("TB1", "MainPanel"),
        ("TB2", "MainPanel"),
        ("TB3", "MainPanel"),
        ("TB4", "MainPanel"),
        ("ZL1", "MainPanel"),
        ("GND", "Tumbler"),
        ("TB5", "HMIPanel"),
    ]
    assert [c.tag for c in tumbler.cables] == ["cbl1", "cbl2", "eth1"]
    c1 = tumbler.device("C1")
    assert c1.location_name == "MainPanel"
    assert c1.options == {"aux": None, "single_phase": False}
    assert [d.tag for d in c1.mounted] == ["OL1", "AUX1"]
    assert tumbler.device("OL1").host is c1
    assert list(tumbler.device("CB1").pins) == ["1L1", "2T1", "3L2", "4T2", "5L3", "6T3"]
    # The CLICK wiring diagram puts X1-X4 on common C1 and X5-X8 on C2, and feeds
    # Y1-Y4 from V1 and Y5-Y6 from V2.
    assert list(tumbler.device("PLC1").pins)[:10] == [
        "C1", "X1", "X2", "X3", "X4", "C2", "X5", "X6", "X7", "X8",
    ]  # fmt: skip
    outputs = {k: str(v) for k, v in tumbler.device("PLC1").parts.items() if k.startswith("y[")}
    assert outputs == {f"y[{n}]": f"Through({'V1' if n <= 4 else 'V2'}, Y{n})" for n in range(1, 7)}
    assert tumbler.device("MTR2").leads == {"1": "WHT/BRN", "2": "BRN/WHT"}
    assert tumbler.device("LS3").leads == {"1": "ORG/BRN", "2": "WHT/ORG"}
    assert tumbler.device("R3").leads == {"2": "White/Purple"}
    assert tumbler.device("TS2").leads == {"2": "Purple"}


def test_tumbler_sheets_in_order(tumbler: ferrule.RecordedProject) -> None:
    assert [s.title for s in tumbler.sheets] == [
        "AC Power",
        "DC & TB Blocks",
        "PLC Inputs",
        "PLC Outputs",
        "PLC - Therm Card",
        "Control",
        "HMI",
        "Burner Loop",
        "Cables",
    ]
    assert [s.tag for s in tumbler.sheets[1].show] == ["TB1", "TB2", "TB3"]
    seqs = [s.seq for s in tumbler.sheets]
    assert seqs == sorted(seqs)


def test_tumbler_burner_loop_rows(tumbler: ferrule.RecordedProject) -> None:
    burner = tumbler.sheets[7]
    call_heat = burner.body[0]
    assert isinstance(call_heat, PowerBlock)
    assert [getattr(s, "name", None) for s in call_heat.sources] == ["CALL_HEAT"]
    ls3 = call_heat.body[0]
    assert isinstance(ls3, WireBlock)
    assert [(e.text, e.labels) for e in elements(ls3)] == [
        ("TB4[1]", ()),
        ("LS3", ("24",)),
        ("TB4[2]", ()),
    ]
    assert ls3.where.line == 210
    coil, inner = ls3.body
    assert isinstance(coil, Endpoint)
    assert isinstance(coil.element, Element)
    assert (coil.verb, coil.element.text, coil.element.part) == ("load", "R4.coil", "coil")
    assert isinstance(inner, WireBlock)
    assert [(e.text, e.part, e.labels) for e in elements(inner)] == [
        ("MTR2.speed", "speed", ("25",)),
        ("TB4[3]", "[3]", ()),
        ("TS1.nc", "contact", ("26",)),
        ("TB4[4]", "[4]", ()),
        ("cbl1[5]", "[5]", ()),
        ("TS2.nc", "contact", ()),
    ]
    call = child(inner, 0, Endpoint).element
    assert isinstance(call, Element)
    assert call.text == "R3.call"


def test_tumbler_named_points(tumbler: ferrule.RecordedProject) -> None:
    names = [(p.name, p.line, p.where.line) for p in tumbler.points]
    assert names == [
        ("L10", 0, 160),
        ("L11", 1, 160),
        ("L12", 2, 160),
        ("CALL_HEAT", 0, 194),
        ("HORN", 0, 197),
    ]
    feed = child(child(tumbler.sheets[0], 2, PowerBlock), 0, WireBlock)
    sub = child(feed, 1, PowerBlock)
    # The box of the 480 V machine has T1 on L10 and L12. The PDF has it on L10 and L11.
    assert sub.sources == [tumbler.points[0], tumbler.points[2]]


def test_tumbler_pin_declarations(tumbler: ferrule.RecordedProject) -> None:
    # A chained .pin() is placed on the line of its own call.
    by_line = [(d.device.tag, d.pins, d.where.line) for d in tumbler.pin_decls]
    assert ("R5-8", ("1", "2", "3", "4"), 118) in by_line
    assert ("R5-8", ("15", "14", "13"), 119) in by_line
    assert ("PLC1", ("GRD",), 109) in by_line
    r58 = [d for d in tumbler.pin_decls if d.device.tag == "R5-8"]
    assert all(d.jumpered for d in r58)
    unused = [(d.device.tag, d.pins, d.where.line) for d in tumbler.spare_decls]
    assert unused == [
        ("PLC1", ("X7", "X8", "Y5", "Y6"), 114),
        (
            "AI2",
            ("TC2+", "TC2-", "TC3+", "TC3-", "TC4+", "TC4-", "Common-1", "Common-2", "Common-3"),
            116,
        ),
    ]


def test_record_twice_gives_two_projects() -> None:
    first = ferrule.record(TUMBLER)
    second = ferrule.record(TUMBLER)
    assert first is not second
    assert len(first.devices) == len(second.devices) == 32
    assert first.devices[0] is not second.devices[0]


def test_record_leaves_imports_and_path_alone(tmp_path: Path) -> None:
    (tmp_path / "parts_of_panel.py").write_text(
        "from ferrule import *\nfrom ferrule.hardware.generic import LimitSwitch\n"
        'MAIN = Location("Main")\nwith MAIN:\n    LS1 = LimitSwitch("LS1")\n',
        encoding="utf-8",
    )
    main = tmp_path / "main.py"
    main.write_text("from parts_of_panel import *\n", encoding="utf-8")
    path = list(sys.path)
    first = ferrule.record(main)
    second = ferrule.record(main)
    assert [d.tag for d in first.devices] == [d.tag for d in second.devices] == ["LS1"]
    assert "parts_of_panel" not in sys.modules
    assert sys.path == path


def test_record_forgets_a_shared_namespace_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    (a / "sheets").mkdir(parents=True)
    b.mkdir()
    (a / "panel.py").write_text(
        "import sheets.one\nimport sheets.shared.helper\n", encoding="utf-8"
    )
    (a / "sheets/one.py").write_text(
        'from ferrule import Sheet\nwith Sheet("A"): ...\n', encoding="utf-8"
    )
    (b / "panel.py").write_text("import sheets\n", encoding="utf-8")
    (b / "sheets.py").write_text(
        'from ferrule import Sheet\nwith Sheet("B"): ...\n', encoding="utf-8"
    )
    (tmp_path / "sheets/shared").mkdir(parents=True)
    (tmp_path / "sheets/shared/helper.py").touch()
    monkeypatch.syspath_prepend(tmp_path)

    assert [s.title for s in ferrule.record(a / "panel.py").sheets] == ["A"]
    assert [s.title for s in ferrule.record(b / "panel.py").sheets] == ["B"]
    assert {"sheets", "sheets.one", "sheets.shared", "sheets.shared.helper"}.isdisjoint(sys.modules)


@pytest.fixture
def outside(tmp_path: Path) -> Iterator[ferrule.RecordedProject]:
    """Give the imports of the test a project, and forget the files of *tmp_path* after the test."""
    before = set(sys.modules)
    project = ferrule.RecordedProject("outside")
    token = _active.set(project)
    yield project
    _active.reset(token)
    spaces = {name: vars(sys.modules[name]) for name in set(sys.modules) - before}
    paths = {x: [y.get("__file__") or "", *y.get("__path__", ())] for x, y in spaces.items()}
    for name in paths:
        if any(path.startswith(str(tmp_path)) for path in paths[name]):
            del sys.modules[name]


def write(folder: Path, files: dict[str, str]) -> Path:
    """Write *files* in *folder*, and return the path of its panel.py."""
    for name, text in files.items():
        path = folder / f"{name}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return folder / "panel.py"


DEVICE = """\
from ferrule import Location
from ferrule.hardware.generic import LimitSwitch
with Location("Main"):
    LS = LimitSwitch("PANEL")
"""
IN_A_LIST = DEVICE.replace('LimitSwitch("PANEL")', '[LimitSwitch("PANEL")]')
SHEET = 'from ferrule import Sheet\nwith Sheet("PANEL"): ...\n'
# Each entry is written twice, once for each panel. The name of the panel replaces PANEL. Each panel
# has one sheet and one device. The last word is the module that a test imports before it records.
LAYOUTS: dict[str, tuple[dict[str, str], str]] = {
    "the package imports its sheets": (
        {
            "panel": "import sheets\n",
            "sheets/__init__": "from . import one\n",
            "sheets/one": DEVICE + SHEET,
        },
        "sheets",
    ),
    "the package gives its sheet another name": (
        {
            "panel": "import sheets\n",
            "sheets/__init__": "from . import one as first\n",
            "sheets/one": DEVICE + SHEET,
        },
        "sheets.one",
    ),
    "a sheet reads its devices through a module": (
        {
            "panel": "import sheets.one\n",
            "sheets/one": "import devices as d\n" + SHEET,
            "devices": DEVICE,
        },
        "sheets.one",
    ),
    "a flat sheet has no device": (
        {"panel": "import devices\nimport control\n", "devices": DEVICE, "control": SHEET},
        "control",
    ),
    "flat devices": (
        {"panel": "from devices import *\n" + SHEET, "devices": DEVICE},
        "devices",
    ),
    "the devices are in a list": (
        {"panel": "import devices\n" + SHEET, "devices": IN_A_LIST},
        "devices",
    ),
    "the package has no __init__.py": (
        {
            "panel": "from devices import *\nfrom sheets import one\n",
            "sheets/one": SHEET,
            "devices": DEVICE,
        },
        "sheets.one",
    ),
    "the package has an empty __init__.py": (
        {"panel": "import sheets.one\n", "sheets/__init__": "", "sheets/one": DEVICE + SHEET},
        "sheets.one",
    ),
    "the drawing takes its sheet from the package": (
        {"panel": "from sheets import one\n", "sheets/__init__": "", "sheets/one": DEVICE + SHEET},
        "sheets.one",
    ),
    "the package declares the device": (
        {
            "panel": "import sheets.power.one\n",
            "sheets/__init__": DEVICE,
            "sheets/power/one": SHEET,
        },
        "sheets.power.one",
    ),
    "the test imports the drawing": (
        {"panel": "from devices import *\n" + SHEET, "devices": DEVICE},
        "panel",
    ),
}


@pytest.mark.parametrize("order", [("pump", "valve"), ("valve", "pump")], ids="-".join)
@pytest.mark.parametrize("name", LAYOUTS)
def test_a_record_depends_only_on_the_files_of_the_drawing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    outside: ferrule.RecordedProject,
    name: str,
    order: tuple[str, str],
) -> None:
    files, first = LAYOUTS[name]
    mains = {
        panel: write(tmp_path / panel, {x: y.replace("PANEL", panel) for x, y in files.items()})
        for panel in order
    }
    monkeypatch.syspath_prepend(tmp_path / "pump")
    path, before = list(sys.path), set(sys.modules)
    importlib.import_module(first)
    loaded = dict(sys.modules)
    spaces = {x: dict(vars(loaded[x])) for x in loaded.keys() - before}
    assert spaces

    def found(panel: str, more: str = "") -> tuple[list[str | None], list[str]]:
        """Record *panel*, with *more* at its end, and check that nothing else is different."""
        text = mains[panel].read_text(encoding="utf-8") + more
        try:
            project = ferrule.record(mains[panel], source=text)
        finally:
            both = loaded.keys() | sys.modules.keys()
            assert [x for x in both if loaded.get(x) is not sys.modules.get(x)] == []
            assert {x: vars(loaded[x]) for x in spaces} == spaces
            assert sys.path == path
            assert _active.get() is outside
        return [s.title for s in project.sheets], [d.tag for d in project.devices]

    for panel in order * 2:
        assert found(panel) == ([panel], [panel])
    a, b = order
    nested = (
        f"import ferrule\nfor x in ferrule.record({str(mains[b])!r}).sheets:\n"
        '    with ferrule.Sheet(f"{x.title} in it"): ...\n'
    )
    assert found(a, nested) == ([a, f"{b} in it"], [a])
    with pytest.raises(RuntimeError, match="bad drawing"):
        found(a, 'raise RuntimeError("bad drawing")\n')


@pytest.mark.parametrize("folder", ["lib", "site-packages"])
def test_record_runs_the_devices_of_a_shared_package_again(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    outside: ferrule.RecordedProject,
    folder: str,
) -> None:
    """The test imported the package, and only the drawing imports the devices in it."""
    places = 'from ferrule import Location\nFIELD = Location("Field")\n'
    write(tmp_path / folder, {"shop/__init__": "", "shop/devices": DEVICE, "places": places})
    text = "from places import FIELD\nfrom shop import devices\n"
    mains = [write(tmp_path / panel, {"panel": text}) for panel in ("pump", "valve")]
    monkeypatch.syspath_prepend(tmp_path / folder)
    importlib.import_module("places")
    shop = importlib.import_module("shop")
    names = dict(vars(shop))
    for main in mains * 2:
        project = ferrule.record(main)
        assert [d.tag for d in project.devices] == ["PANEL"]
        assert [x.name for x in project.locations] == ["Field", "Main"]
        assert sys.modules["shop"] is shop
        assert vars(shop) == names
        assert "shop.devices" not in sys.modules


@pytest.mark.parametrize(
    "text",
    [
        'Project("Pump", company="ACME")\n',
        "import devices as d\nd.K1.mount(d.OL1)\n",
    ],
    ids=["only the project", "only a mount"],
)
def test_record_runs_an_installed_file_again_for_each_declaration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outside: ferrule.RecordedProject, text: str
) -> None:
    write(tmp_path / "site-packages", {"shop": "from ferrule import Project\n" + text})
    devices = (
        "from ferrule import Location\nfrom ferrule.hardware.generic import Contactor, Overload\n"
        'with Location("Main"):\n    K1, OL1 = Contactor("K1"), Overload("OL1")\n'
    )
    main = write(tmp_path / "pump", {"panel": "import devices, shop\n", "devices": devices})
    monkeypatch.syspath_prepend(tmp_path / "site-packages")
    monkeypatch.syspath_prepend(tmp_path / "pump")
    importlib.import_module("shop")
    for _ in range(2):
        project = ferrule.record(main)
        assert (project.declared_at is None) == ("Project(" not in text)
        assert len(project.mounts) == text.count("mount")


RECORDS = 'from pathlib import Path\nimport ferrule\nMAIN = Path(__file__).parent / "panel.py"\n'
AT_ONCE = RECORDS + "PROJECT = ferrule.record(MAIN)\n"
LATER = RECORDS + "def project(): return ferrule.record(MAIN)\n"
USES_IT = "from plant import *\nfrom plant.devices import *\n" + SHEET


@pytest.mark.parametrize(
    "files, first",
    [
        ({"plant/__init__": AT_ONCE, "plant/panel": USES_IT}, "plant"),
        ({"plant/__init__": DEVICE + AT_ONCE, "plant/panel": USES_IT}, "plant"),
        (
            {"plant/__init__": "from plant import devices\n" + AT_ONCE, "plant/panel": USES_IT},
            "plant",
        ),
        (
            {"plant/__init__": "", "plant/run": AT_ONCE, "plant/panel": "import plant.run\n"},
            "plant.run",
        ),
        ({"plant/__init__": "", "run": AT_ONCE, "panel": "import plant\nimport run\n"}, "run"),
        (
            {"run": AT_ONCE.replace(")\n", ', source="import run")\n'), "panel": SHEET},
            "run",
        ),
        (
            {
                "run": AT_ONCE,
                "panel": AT_ONCE.replace("panel.py", "other.py"),
                "other": "import run\n",
            },
            "run",
        ),
    ],
    ids=[
        "a package",
        "a package with a device",
        "a package that imports its devices",
        "a module of a package",
        "a helper",
        "other source",
        "by way of another drawing",
    ],
)
def test_record_says_that_a_drawing_records_itself_without_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    outside: ferrule.RecordedProject,
    files: dict[str, str],
    first: str,
) -> None:
    write(tmp_path, {"plant/devices": DEVICE, **files})
    monkeypatch.syspath_prepend(tmp_path)
    path = list(sys.path)
    with pytest.raises(
        RuntimeError, match=r"Recording panel\.py runs .*, line \d+, which records"
    ) as e:
        importlib.import_module(first)
    assert "after the import: in a function" in str(e.value)
    assert first not in sys.modules
    assert sys.path == path
    assert _active.get() is outside


def test_record_in_a_function_of_the_package_of_the_drawing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outside: ferrule.RecordedProject
) -> None:
    """This is what the error tells the user to write."""
    write(
        tmp_path / "plant",
        {"__init__": "from plant import devices\n" + LATER, "devices": DEVICE, "panel": USES_IT},
    )
    monkeypatch.syspath_prepend(tmp_path)
    plant = importlib.import_module("plant")
    devices = plant.devices
    for _ in range(2):
        project = plant.project()
        assert [s.title for s in project.sheets] == ["PANEL"]
        assert [d.tag for d in project.devices] == ["PANEL"]
        assert sys.modules["plant"] is plant
        assert plant.devices is devices is sys.modules["plant.devices"]


def test_record_in_a_test_module_that_python_still_imports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outside: ferrule.RecordedProject
) -> None:
    """The drawing doesn't import the test, so the test can record it at its top level."""
    use = "from devices import *\n"
    write(tmp_path, {"devices": DEVICE, "panel": use + SHEET, "test_it": use + AT_ONCE})
    monkeypatch.syspath_prepend(tmp_path)
    project = importlib.import_module("test_it").PROJECT
    assert [s.title for s in project.sheets] == ["PANEL"]
    assert [d.tag for d in project.devices] == ["PANEL"]


def test_record_from_a_sheet_with_the_name_of_another_sheet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outside: ferrule.RecordedProject
) -> None:
    """The sheet of the valve runs while the pump is recorded, and the pump has its own."""
    texts = {"panel": "import sheets.one\n", "sheets/one": SHEET}
    pump = write(tmp_path / "pump", {x: y.replace("PANEL", "pump") for x, y in texts.items()})
    texts["sheets/one"] = (
        f"import ferrule\nfor x in ferrule.record({str(pump)!r}).sheets:\n"
        "    with ferrule.Sheet(x.title): ...\n"
    )
    valve = write(tmp_path / "valve", texts)
    assert [s.title for s in ferrule.record(valve).sheets] == ["pump"]


def test_record_runs_no_module_of_python_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outside: ferrule.RecordedProject
) -> None:
    """A second `dataclasses` would not know the fields of the types that ferrule made."""
    text = (
        "import dataclasses\nfrom ferrule.device import Device\nfrom ferrule.parts import Load\n"
        '@dataclasses.dataclass(kw_only=True)\nclass Mine(Device):\n    coil = Load("A1", "A2")\n'
        + DEVICE
        + '    LS2 = dataclasses.replace(LS, tag="LS2")\n    K1 = Mine("K1")\n'
    )
    main = write(tmp_path, {"panel": text})
    monkeypatch.syspath_prepend(tmp_path)
    importlib.import_module("panel")
    # The call of the type is in `dataclasses`, so that file declared LS2.
    assert dataclasses.__file__ in [d.where.file for d in outside.devices]
    assert [d.tag for d in ferrule.record(main).devices] == ["PANEL", "LS2", "K1"]


def test_record_with_modules_that_a_test_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outside: ferrule.RecordedProject
) -> None:
    """One is a script, one has no `__dict__` and one is None. The drawing imports the script."""

    class Bare:
        __slots__ = ()

    main = write(
        tmp_path,
        {"panel": "import __main__, devices\nimport sheets.one\n", "devices": DEVICE}
        | {"sheets/one": SHEET},
    )
    script = ModuleType("__main__")
    script.__file__ = str(tmp_path / "script.py")
    monkeypatch.syspath_prepend(tmp_path)
    importlib.import_module("sheets.one")
    made = {"__main__": script, "sheets": Bare(), "sheets.two": None}
    with monkeypatch.context() as patch:
        for name in made:
            patch.setitem(sys.modules, name, made[name])
        project = ferrule.record(main)
        assert [s.title for s in project.sheets] == ["PANEL"]
        assert {name: sys.modules[name] for name in made} == made


def test_record_during_test_module_import(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    plant = tmp_path / "recording_plant"
    tests = plant / "tests"
    tests.mkdir(parents=True)
    (plant / "__init__.py").write_text(
        "from ferrule import Location\nfrom ferrule.hardware.generic import LimitSwitch\n"
        'with Location("Main"):\n    LS1 = LimitSwitch("LS1")\n',
        encoding="utf-8",
    )
    (tests / "__init__.py").touch()
    (tests / "test_panel.py").write_text(
        "from pathlib import Path\nimport ferrule\n"
        'P = ferrule.record(Path(__file__).parents[2] / "panel.py")\n',
        encoding="utf-8",
    )
    (tmp_path / "panel.py").write_text(
        'import recording_plant\nfrom ferrule import Sheet\nwith Sheet("A"): ...\n',
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(tmp_path)
    token = _active.set(ferrule.RecordedProject("outside"))
    try:
        parent = importlib.import_module("recording_plant.tests")
        name = "recording_plant.tests.test_panel"
        module = importlib.import_module(name)
        assert sys.modules[name] is vars(parent)["test_panel"] is module
        assert sys.modules["recording_plant.tests"] is parent
        assert [d.tag for d in module.P.devices] == ["LS1"]
    finally:
        _active.reset(token)
        for name in list(sys.modules):
            if name == "recording_plant" or name.startswith("recording_plant."):
                sys.modules.pop(name)


# ── what the recorder leaves out ───────────────────────────────────────


def test_unknown_part_is_a_finding() -> None:
    finding = refused(ferrule.record(TUMBLER, source=edit(192, "load(C1)", "load(C1.coill)")))
    assert (finding.code, finding.where.line) == ("unknown-part", 192)
    assert "coil" in finding.hint and "poles" in finding.hint
    assert caret_text(finding) == "coill"


@pytest.mark.parametrize(
    ("line", "old", "new", "label", "hint"),
    [
        (
            182,
            'PLC1.y[1]("9")',
            'PLC1.y[1][2]("9")',
            "PLC1.y[1] takes no index",
            'write PLC1.y[1]("9")',
        ),
        (210, "TB4[1], LS3", "TB4[1][2], LS3", "TB4[1] takes no index", "write TB4[1]"),
        (192, "load(C1)", "load(C1.coil[1])", "C1.coil takes no index", "write C1.coil"),
        # The hint keeps the wire numbers and the .nc that the row wrote.
        (
            182,
            'PLC1.y[1]("9")',
            'PLC1.y[1]("9")[2]',
            "PLC1.y[1] takes no index",
            'write PLC1.y[1]("9")',
        ),
        (210, 'LS3("24")', 'LS3("24")[1]', "LS3 takes no index", 'write LS3("24")'),
        (212, 'TS1.nc("26")', '(TS1.nc("26"))[1]', "TS1.nc takes no index", 'write TS1.nc("26")'),
    ],
)
def test_an_index_on_a_part_with_none_is_a_finding(
    line: int, old: str, new: str, label: str, hint: str
) -> None:
    finding = refused(ferrule.record(TUMBLER, source=edit(line, old, new)))
    assert (finding.code, finding.where.line) == ("unknown-part", line)
    assert (finding.message, finding.hint) == (label, hint)


@pytest.mark.parametrize("index", ["1, 2", "1:3", "[1, 2]", "range(1, 3)"])
def test_several_indexes_on_a_family_raise(index: str) -> None:
    finding = refused(ferrule.record(TUMBLER, source=edit(182, "PLC1.y[1]", f"PLC1.y[{index}]")))
    assert (finding.code, finding.where.line) == ("unknown-part", 182)
    assert finding.message == "PLC1.y takes one index"
    assert finding.hint == "name one of its parts: PLC1.y[1] to PLC1.y[6]"
    assert caret_text(finding) == f"PLC1.y[{index}]"


@pytest.mark.parametrize(
    ("row", "label", "hint"),
    [
        ('PLC1.y("9")[1]', "wire number on PLC1.y", 'write PLC1.y[1]("9")'),
        ('PLC1.y("9", "10")[1]', "wire number on PLC1.y", 'write PLC1.y[1]("9,10")'),
        ("PLC1.y.nc[1]", ".nc on PLC1.y", "write PLC1.y[1].nc"),
        ('PLC1.y.nc("9")[1]', ".nc and wire number on PLC1.y", 'write PLC1.y[1].nc("9")'),
    ],
)
def test_a_wire_number_or_nc_on_a_family_is_a_finding(row: str, label: str, hint: str) -> None:
    # Each one belongs on one part. Without the finding, the index would drop it.
    finding = refused(ferrule.record(TUMBLER, source=edit(182, 'PLC1.y[1]("9")', row)))
    assert (finding.code, finding.where.line) == ("unknown-part", 182)
    assert finding.message == f"{label}, which is a family and not one part"
    assert finding.hint == hint


def test_unknown_pin_is_a_finding() -> None:
    finding = refused(
        ferrule.record(TUMBLER, source=edit(121, 'SailRelay")', 'SailRelay").pin("A3", AC_24V_B)'))
    )
    assert (finding.code, finding.where.line) == ("unknown-pin", 121)
    assert "A1" in finding.hint and "A2" in finding.hint
    assert caret_text(finding) == '"A3"'


def test_device_outside_location_is_a_finding() -> None:
    finding = refused(ferrule.record(TUMBLER, source=edit(150, "", 'FU9 = Fuse("FU9")')))
    assert (finding.code, finding.where.line) == ("outside-location", 150)
    assert "with MAIN:" in finding.hint


def test_strip_outside_location_is_a_finding() -> None:
    finding = refused(ferrule.record(TUMBLER, source=edit(150, "", 'TB9 = Strip("TB9")')))
    assert (finding.code, finding.where.line) == ("outside-location", 150)
    assert "declare it inside one" in finding.hint
    assert caret_text(finding) == 'Strip("TB9")'


def test_strips_in_two_locations_can_share_a_tag(tumbler: ferrule.RecordedProject) -> None:
    # The second TB1 lists no terminals, so no wire names one and the two can't be mixed up.
    source = edit(145, 'Horn("AS1")', 'Horn("AS1"); TB9 = Strip("TB1")')
    project = ferrule.record(TUMBLER, source=source)
    assert project.findings == []
    assert len(project.strips) == len(tumbler.strips) + 1
    codes = [f.code for f in ferrule.build(project).findings]
    assert codes == [f.code for f in ferrule.build(tumbler).findings]


def test_wire_without_power_is_a_finding() -> None:
    finding = refused(
        ferrule.record(TUMBLER, source=edit(222, "...", "with wire(LS1): sense(PLC1.x[7])"))
    )
    assert (finding.code, finding.where.line) == ("wire-outside-power", 222)
    assert finding.hint == "put it in one: with power(...), wire(...): ..."


def test_bad_option_value_lists_the_allowed_values() -> None:
    source = edit(97, 'GMCB_3D_1("CB1")', 'Breaker("CB1", poles=4)')
    finding = refused(ferrule.record(TUMBLER, source=source))
    assert (finding.code, finding.where.line) == ("option-value", 97)
    assert finding.hint == "give poles one of 1, 2, 3"
    assert caret_text(finding) == "poles=4"


def test_a_part_keyword_is_a_type_error() -> None:
    # The part class names the part, so part= is no keyword of a declaration.
    with pytest.raises(TypeError, match="part"):
        ferrule.record(
            TUMBLER, source=edit(116, '"Therm card", cpu=', '"Therm card", part="X", cpu=')
        )


def test_unknown_option_is_a_type_error() -> None:
    with pytest.raises(TypeError, match="pole"):
        ferrule.record(TUMBLER, source=edit(97, '"CB1")', '"CB1", pole=3)'))


# ── device types ───────────────────────────────────────────────────────

PART_CLASS = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.hardware.generic import ControlRelay


class X1(ControlRelay):
    part = "X-1"
    maker = "Maker A"
    catalog = "Relay, 24 VDC coil"


@dataclass(kw_only=True)
class Slow(X1):
    delay: float = 0.5


with Location("Main"):
    R1 = X1("R1", "Run")
    R2 = Slow("R2")
    R3 = ControlRelay("R3")
"""


def test_a_part_class_with_no_decorator_keeps_its_facts_on_each_device(tmp_path: Path) -> None:
    # A plain class attribute is no dataclass field, so the generated __init__ leaves it alone,
    # even under a subclass that @dataclass adds an option to.
    path = tmp_path / "panel.py"
    path.write_text(PART_CLASS, encoding="utf-8")
    project = ferrule.record(path)
    facts = {
        rec.tag: (rec.type, rec.generic, rec.part, rec.maker, rec.catalog)
        for rec in project.devices
    }
    assert facts == {
        "R1": ("X1", "ControlRelay", "X-1", "Maker A", "Relay, 24 VDC coil"),
        "R2": ("Slow", "ControlRelay", "X-1", "Maker A", "Relay, 24 VDC coil"),
        "R3": ("ControlRelay", "ControlRelay", None, None, None),
    }
    assert project.device("R1").description == "Run"


def test_an_annotated_part_fact_is_refused() -> None:
    # Under @dataclass, the annotation would make `part` a keyword of the declaration again.
    with pytest.raises(TypeError, match=r"Bad\.part: .* write it as a plain class attribute"):

        @dataclass(kw_only=True)
        class Bad(Breaker):
            part: str = "X-1"  # ty: ignore[incompatible-attribute-override]


@pytest.mark.parametrize("name", ["part", "maker", "catalog"])
def test_a_part_fact_that_is_not_text_is_refused(name: str) -> None:
    with pytest.raises(TypeError, match=rf"Bad\.{name}: 5 is not text"):
        type("Bad", (Breaker,), {name: 5})


@pytest.mark.parametrize("name", ["part", "maker", "catalog"])
@pytest.mark.parametrize("blank", ["", "  "])
def test_a_blank_part_fact_is_refused(name: str, blank: str) -> None:
    # A blank part number would put the device on a BOM line with no part number.
    with pytest.raises(TypeError, match=rf"Bad\.{name}: the text is blank"):
        type("Bad", (Breaker,), {name: blank})


def test_part_named_like_a_device_method_is_refused() -> None:
    with pytest.raises(TypeError, match="Rename the part"):

        @dataclass(kw_only=True)
        class Bad(Device):
            pin = Load("A1", "A2")  # ty: ignore[incompatible-attribute-override]


def test_option_and_part_can_share_a_name(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(
        "from ferrule import *\n"
        "from ferrule.hardware.generic import Contactor\n"
        'with Location("Main"):\n'
        '    C1 = Contactor("C1", aux="NO")\n',
        encoding="utf-8",
    )
    c1 = ferrule.record(path).device("C1")
    assert str(c1.options["aux"]) == "NO"
    assert "aux" in c1.parts


def test_unconfirmed_labels_are_marked(tumbler: ferrule.RecordedProject) -> None:
    assert not tumbler.device("PWS1").pins["PE"].confirmed
    assert not tumbler.device("HMI1").pins["ETH"].confirmed
    # The aux block keeps its own pins. Fuji's catalog confirms 53-54.
    assert tumbler.device("AUX1").pins["54"].confirmed
    spares = [n for n, p in tumbler.device("T1").pins.items() if p.spare]
    # The taps that no voltage uses, terminal 2 of the secondary, which has no voltage, and the
    # earth pin, which a drawing may leave out.
    assert spares == ["240v-7", "208v-2", "2", "115v-4", "PE"]


def test_as_names_on_shared_and_split_with_statements(tmp_path: Path) -> None:
    path = tmp_path / "panel.py"
    path.write_text(
        """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
(DC_24V,) = Rail.supply("DC_24V")
with MAIN:
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    R1 = ControlRelay("R1")
with Sheet("S"):
    with power(DC_24V):
        with wire(LS1.no) as A, wire(LS2.no) as B, wire(R1.contact):
            ...
        with wire(
            LS2.no,
        ) as (C,):
            ...
    with power(A, B, C):
        load(R1)
""",
        encoding="utf-8",
    )
    project = ferrule.record(path)
    assert [(p.name, p.where.line) for p in project.points] == [("A", 11), ("B", 11), ("C", 13)]
    # The third item has no `as` and nothing in its body.
    assert [(f.code, f.where.line) for f in project.findings] == [("open-wire", 11)]


def test_record_forgets_only_what_it_imported(tmp_path: Path) -> None:
    lib = tmp_path / "lib" / "helper_pkg"
    lib.mkdir(parents=True)
    (lib / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "decl.py").write_text(
        "from ferrule import *\nfrom ferrule.hardware.generic import LimitSwitch\n"
        'MAIN = Location("Main")\nwith MAIN:\n    LS1 = LimitSwitch("LS1")\n',
        encoding="utf-8",
    )
    main = tmp_path / "main.py"
    main.write_text(
        "import helper_pkg\nfrom decl import *\nassert helper_pkg.VALUE == 1\n", encoding="utf-8"
    )
    sys.path.insert(0, str(tmp_path / "lib"))
    sys.path.insert(0, str(tmp_path))
    try:
        import decl  # records into the ambient project
        import helper_pkg

        # A module that declares nothing runs again too, so the record has the value of its file.
        helper_pkg.VALUE = 2
        project = ferrule.record(main)
        assert sys.modules["helper_pkg"] is helper_pkg
        assert helper_pkg.VALUE == 2
        # A sheet file imported before runs again, into the record's project.
        assert [d.tag for d in project.devices] == ["LS1"]
        assert sys.modules["decl"] is decl
        assert decl.LS1 is not None
    finally:
        sys.path.remove(str(tmp_path / "lib"))
        sys.path.remove(str(tmp_path))
        sys.modules.pop("helper_pkg", None)
        sys.modules.pop("decl", None)


# ── options that build a part of the same name ─────────────────────────


@pytest.fixture
def declaring() -> Iterator[ferrule.RecordedProject]:
    project = ferrule.RecordedProject("test")
    token = _active.set(project)
    try:
        with ferrule.Location("Main"):
            yield project
    finally:
        _active.reset(token)


def test_option_value_builds_the_part_and_the_name_means_the_part(
    declaring: ferrule.RecordedProject,
) -> None:
    c1 = Contactor("C1", aux="NO")
    aux = assert_type(c1.aux, ContactRef)
    assert aux.part == "aux"
    assert str(declaring.device("C1").options["aux"]) == "NO"
    cb1 = Breaker("CB1", poles=2)
    assert assert_type(cb1.poles, Ref).part == "poles"
    assert list(declaring.device("CB1").pins) == ["1", "2", "3", "4"]


def test_a_rule_that_is_not_a_static_method_is_refused() -> None:
    with pytest.raises(TypeError, match="check is not a static method"):

        @dataclass(kw_only=True)
        class Bad(Device):
            coil = Load("A1", "A2")

            def check(self, view: Any) -> list[Any]:
                return []


def test_only_a_through_part_takes_guards() -> None:
    with pytest.raises(TypeError, match="guards"):
        Load("A1", "A2", guards="top:coil")  # ty: ignore[unknown-argument]


def test_a_jumper_option_must_be_the_hosts(declaring: ferrule.RecordedProject) -> None:
    @dataclass(kw_only=True)
    class Bad(Device):
        bridged: bool = False
        coil = Load("A1", "A2")
        top = Attach(kind="k", plug=True)
        link = Jumper("A1", "top:A2", when="bridged")

    assert Bad("B1")._rec.jumpers == {}
    assert "names an option of Bad itself" in class_mistake(declaring)


def test_a_guard_must_name_a_pin_label_or_part_of_its_type(
    declaring: ferrule.RecordedProject,
) -> None:
    @dataclass(kw_only=True)
    class Good(Device):
        coil = Load("A1", Pin("A2", label="K"))
        by_part = Contact(nc=("11", "12"), guards="coil")
        by_pin = Contact(nc=("21", "22"), guards="A1")
        by_label = Contact(nc=("31", "32"), guards="K")

    Good("G1")

    @dataclass(kw_only=True)
    class Bad(Device):
        trip = Contact(nc=("95", "96"), guards="lamp")

    assert Bad("B1")._rec.parts["trip"].guards is None
    finding = refused(declaring)
    assert finding.code == "unknown-pin"
    assert finding.message == "the Contact trip of Bad guards lamp, which Bad doesn't have"


def test_joins_names_two_pins_of_its_type_or_more(declaring: ferrule.RecordedProject) -> None:
    @dataclass(kw_only=True)
    class Empty(Device):
        coil = Load("A1", "A2")
        commons = Joins()

    assert Empty("E1")._rec.joins == ()
    assert "this Joins names no pin" in class_mistake(declaring)
    declaring.findings.clear()

    @dataclass(kw_only=True)
    class One(Device):
        coil = Load("A1", "A2")
        commons = Joins("A1")

    assert One("O1")._rec.joins == ()
    said = "the Joins commons of One names one pin, A1, and joins it to nothing"
    assert said in class_mistake(declaring)
    declaring.findings.clear()

    @dataclass(kw_only=True)
    class Bad(Device):
        coil = Load("A1", "A2")
        commons = Joins("A2", "B2")

    # A wrong name can mean a second pin, so it is the only mistake.
    assert Bad("B1")._rec.joins == ()
    finding = refused(declaring)
    assert finding.code == "unknown-pin"
    assert finding.message == "the Joins commons of Bad names B2, which Bad doesn't have"


def test_joins_and_attach_read_a_pin_label_or_part(declaring: ferrule.RecordedProject) -> None:
    @dataclass(kw_only=True)
    class Card(Device):
        c1 = Pin("C1", label="Common")
        c2 = Pin("C2", label="Common")
        coil = Load("A1", "A2")
        commons = Joins("Common")
        face = Attach("coil", kind="coil")
        side = Attach("Common", "A1", kind="k", plug=True)

    rec = Card("K1")._rec
    assert rec.joins == (("C1", "C2"),)
    assert rec.attach["face"].pins == ("A1", "A2")
    assert rec.attach["side"].pins == ("C1", "C2", "A1")
    assert rec.attach["side"].plug

    @dataclass(kw_only=True)
    class Bad(Device):
        coil = Load("A1", "A2")
        face = Attach("lamp", kind="coil")

    # A second device with the face adds no finding.
    assert not Bad("B1")._rec.attach and not Bad("B2")._rec.attach
    finding = refused(declaring)
    assert finding.code == "unknown-pin"
    assert finding.message == "the face face of Bad names lamp, which Bad doesn't have"
    assert finding.hint == "use a pin of Bad: A1, A2"


def test_a_jumper_end_is_one_pin(declaring: ferrule.RecordedProject) -> None:
    @dataclass(kw_only=True)
    class Good(Device):
        coil = Load("A1", Pin("A2", label="K"))
        top = Attach(kind="k", plug=True)
        link = Jumper("K", "top:5L3")

    Good("G1")

    @dataclass(kw_only=True)
    class Bad(Device):
        coil = Load("A1", "A2")
        top = Attach(kind="k", plug=True)
        link = Jumper("coil", "top:5L3")

    assert Bad("B1")._rec.jumpers == {}
    assert "names coil, which is 2 pins, A1 and A2" in class_mistake(declaring)


def test_option_without_its_part_has_no_part(declaring: ferrule.RecordedProject) -> None:
    c1 = Contactor("C1")
    assert declaring.device("C1").options["aux"] is None
    c1.aux  # noqa: B018
    assert "no part 'aux'" in refused(declaring).message


def test_required_option_must_be_given(declaring: ferrule.RecordedProject) -> None:
    Breaker("CB1")  # Type checkers accept this. The recorder reports it.
    assert "poles" in refused(declaring).message
    assert declaring.devices == []


# ── The memory of a drawing ───────────────────────────────────────────


FAMILY_TYPE = """import enum
from dataclasses import dataclass
from typing import Literal
from ferrule import *
from ferrule.device import Device, Each
from ferrule.hardware.generic import ControlRelay
from ferrule.parts import Contact
class Mode(enum.Enum):
    A = "a"
    B = "b"
    def label(self): return self.value
@dataclass(kw_only=True)
class {name}(Device):
    {option}
    contact = Each(symbol="mushroom")
    def define(self):
        return {{"contact[1]": Contact(no=("13", "14"))}}
P, N = Rail.supply("P", "N", volts="24vdc")
with Location("Main"):
    D1 = {name}("D1")
    R1 = ControlRelay("R1").spare("contact")
with Sheet("S"):
    with power(P, ret=N):
        with wire(D1.contact[1]): load(R1)
"""


@pytest.mark.parametrize(
    "option", ["", "mode: Literal[Mode.A, Mode.B] = Mode.A"], ids=["plain", "an enum as an option"]
)
def test_a_dropped_drawing_leaves_none_of_its_device_types_in_memory(
    tmp_path: Path, option: str
) -> None:
    """A method refers to the globals of its drawing file. So one type left in memory keeps the whole project."""
    name = "TypeOfADroppedDrawing"
    path = tmp_path / "panel.py"
    path.write_text(FAMILY_TYPE.format(name=name, option=option), encoding="utf-8")

    def alive() -> int:
        # Python's typing module keeps the last 128 annotations of each kind, such as a `Literal`.
        for clear in getattr(typing, "_cleanups"):  # noqa: B009
            clear()
        gc.collect()
        # `type(o)` and not `isinstance()`, which would read a dead weak proxy of another test.
        types = [o for o in gc.get_objects() if issubclass(type(o), type)]
        return sum(o.__name__ == name for o in types)

    project = ferrule.record(path)
    assert package(ferrule.build(project)).pages
    assert project.devices[0].part_symbols == {"contact": "mushroom"}
    assert alive() == 1
    del project
    assert alive() == 0


def test_a_type_has_the_families_that_its_nearest_classes_declare() -> None:
    class Mushroom(Device):
        contact = Each(symbol="mushroom")

    class Same(Mushroom):
        pass

    class NoSymbol(Mushroom):
        contact = Each()

    class OnePart(Mushroom):
        contact = Contact(no=("13", "14"))  # ty: ignore[incompatible-attribute-override]

    class Again(OnePart):
        contact = Each(symbol="contact")  # ty: ignore[incompatible-attribute-override]

    class Mixin:
        input = Each()

    class Mixed(Mixin, Mushroom):
        pass

    def symbols(cls: type[Device]) -> dict[str, str | None]:
        return {name: each.symbol for name, each in cls._families.items()}

    assert symbols(Device) == {}
    assert symbols(Mushroom) == symbols(Same) == {"contact": "mushroom"}
    assert symbols(NoSymbol) == {"contact": None}
    assert symbols(OnePart) == {}
    assert symbols(Again) == {"contact": "contact"}
    assert symbols(Mixed) == {"contact": "mushroom", "input": None}


TEXT_TYPES = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device, PartOption
from ferrule.hardware.generic import Thermocouple
from ferrule.parts import Source
class Fixed(Thermocouple, type=5): pass
@dataclass(kw_only=True)
class Named(Device):
    mode: str = "a"
    end: "str | None" = None
    out: PartOption[str | None] = PartOption(None)
    def define(self): return {self.mode: Source("1")}
@dataclass(kw_only=True)
class Unread(Named):
    other: "Missing | None" = None
AUTO = object()
@dataclass
class Own(Device):
    mode: str = None
    kind: str = AUTO
    out: PartOption[str] = PartOption(None)
    def define(self): return {"out": Source("1")}
with Location("Main"):
"""


@pytest.mark.parametrize(
    ("device", "name", "line", "left"),
    [
        ('Thermocouple("D1", type=5)', "type", 24, None),
        ('Fixed("D1")', "type", 6, None),
        ('Named("D1", mode=5)', "mode", 24, "<5>"),
        ('Named("D1", end=5)', "end", 24, None),
        ('Named("D1", out=5)', "out", 24, None),
        ('Unread("D1", mode=5)', "mode", 24, "<5>"),
        ('Own("D1", mode=5)', "mode", 24, "<5>"),
    ],
)
def test_a_text_option_that_is_not_text_is_a_finding_and_the_device_stays(
    tmp_path: Path, device: str, name: str, line: int, left: str | None
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(f"{TEXT_TYPES}    D1 = {device}\n", encoding="utf-8")
    project = ferrule.record(path)
    (found,) = project.findings
    assert (found.code, found.where.line, found.frames[0].label, found.hint) == (
        "text-value",
        line,
        "5 is not text",
        f'write the text in quotes, such as {name}="..."',
    )
    assert caret_text(found) == f"{name}=5"
    (rec,) = project.devices
    assert rec.options[name] == left


@pytest.mark.parametrize(
    "device", ['Thermocouple("D1", type="K")', 'Named("D1")', 'Unread("D1")', 'Own("D1")']
)
def test_a_text_option_with_text_or_its_default_has_no_finding(tmp_path: Path, device: str) -> None:
    path = tmp_path / "panel.py"
    path.write_text(f"{TEXT_TYPES}    D1 = {device}\n", encoding="utf-8")
    assert ferrule.record(path).findings == []
