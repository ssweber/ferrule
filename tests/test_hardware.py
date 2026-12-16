"""The type catalog in ferrule.hardware, and what `from ferrule import *` imports."""

from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest

import ferrule
import ferrule.hardware
from ferrule import Device
from ferrule.built import BuiltDevice

FOLDER = Path(ferrule.hardware.__file__).parent
TUMBLER = FOLDER.parents[2] / "examples" / "tumbler" / "tumbler.py"
FILES = sorted(FOLDER.rglob("*.py"))
CATALOG = [p for p in FILES if p.name != "__init__.py"]


def module_name(path: Path) -> str:
    parts = path.relative_to(FOLDER).with_suffix("").parts
    return ".".join(("ferrule", "hardware", *parts))


def private_imports(path: Path) -> list[tuple[int, str]]:
    """Return each import of ferrule in *path* that a type catalog module may not make.

    A module may import a name that `ferrule.__all__` lists, and anything from
    the type catalog itself by absolute name, such as a generic type to subclass. Each entry is
    (line, what the statement imports).
    """
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "ferrule" and not in_catalog(alias.name):
                    found.append((node.lineno, f"import {alias.name}"))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                found.append((node.lineno, f"from {'.' * node.level}{module} import"))
            elif module == "ferrule":
                for alias in node.names:
                    if alias.name not in ferrule.__all__:
                        found.append((node.lineno, f"from ferrule import {alias.name}"))
            elif module.split(".")[0] == "ferrule" and not in_catalog(module):
                found.append((node.lineno, f"from {module} import"))
    return found


def in_catalog(module: str) -> bool:
    return module == "ferrule.hardware" or module.startswith("ferrule.hardware.")


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_a_catalog_module_imports_only_what_ferrule_exports(path: Path) -> None:
    # A shipped type can do only what a type in a shop's own file can do.
    assert private_imports(path) == [], f"{path.name} imports what ferrule.__all__ does not list"


def test_the_import_check_finds_a_private_import(tmp_path: Path) -> None:
    path = tmp_path / "shop.py"
    path.write_text(
        "from ferrule import Device, Load, Ref\n"
        "from ferrule.parts import Pin\n"
        "import ferrule.device\n"
        "from . import generic\n"
        "from ferrule.hardware.generic import Contactor\n"
        "import ferrule.hardware.automationdirect\n"
        "from ferrule.hardwarex import Thing\n",
        encoding="utf-8",
    )
    assert private_imports(path) == [
        (1, "from ferrule import Ref"),
        (2, "from ferrule.parts import"),
        (3, "import ferrule.device"),
        (4, "from . import"),
        (7, "from ferrule.hardwarex import"),
    ]


def test_the_star_import_brings_no_device_type() -> None:
    names: dict[str, object] = {}
    exec("from ferrule import *", names)
    types = [n for n, v in names.items() if isinstance(v, type) and issubclass(v, Device)]
    assert types == ["Device"]


def test_each_catalog_module_lists_the_types_it_defines() -> None:
    listed: dict[str, str] = {}
    for path in CATALOG:
        module = importlib.import_module(module_name(path))
        defined = {
            name
            for name, value in vars(module).items()
            if isinstance(value, type)
            and issubclass(value, Device)
            and value.__module__ == module.__name__
        }
        assert set(module.__all__) == defined, module.__name__
        for name in defined:
            assert name not in listed, f"{name} is in {listed.get(name)} and {module.__name__}"
            listed[name] = module.__name__
    assert listed["C0_10DD2E_D"] == "ferrule.hardware.automationdirect"
    assert listed["PlcModule"] == "ferrule.hardware.generic"
    assert listed["Contactor"] == "ferrule.hardware.generic"


# The labels of each part of the generic types that carry standard markings (decisions #213, #214),
# and of each pin that is in no part, such as an earth, by the tag that GENERICS declares.
STANDARD = {
    "CB1": {"poles": ("1", "2", "3", "4", "5", "6")},
    "FU1": {"path": ("1", "2")},
    "R1": {"coil": ("A1", "A2"), "contact": ("13", "14")},
    "LS1": {"contact": ("13", "14")},
    "TS1": {"contact": ("11", "12")},
    "TH1": {"junction": ("+", "-")},
    "HMI1": {"power": ("+", "-"), "ethernet": ("ETH",), "": ("FG",)},
}
GENERICS = """\
from ferrule import *
from ferrule.hardware.generic import (
    HMI, Breaker, ControlRelay, Fuse, LimitSwitch, TempSwitch, Thermocouple
)
with Location("Main"):
    CB1 = Breaker("CB1", poles=3).unused()
    FU1 = Fuse("FU1").unused()
    R1 = ControlRelay("R1").unused()
    LS1 = LimitSwitch("LS1").unused()
    TS1 = TempSwitch("TS1").unused()
    TH1 = Thermocouple("TH1").unused()
    HMI1 = HMI("HMI1").unused()
"""
# The labels that the Tumbler PDF prints for the devices of its stand-in classes, and the
# tag in GENERICS of the generic type that each stand-in relabels.
TUMBLER_PRINTS = {
    "CB1": ("CB1", {"poles": ("1L1", "2T1", "3L2", "4T2", "5L3", "6T3")}),
    "FU1": ("FU1", {"path": ("1L1", "2T1")}),
    "R4": ("R1", {"coil": ("A1", "A2"), "contact": ("1", "2")}),
    "LS1": ("LS1", {"contact": ("1", "2")}),
    "TS1": ("TS1", {"contact": ("1", "2")}),
    "TH1": ("TH1", {"junction": ("1", "2")}),
    "HMI1": ("HMI1", {"power": ("1", "2"), "ethernet": ("ETH",), "": ("3",)}),
}


@pytest.fixture(scope="module")
def generics(tmp_path_factory: pytest.TempPathFactory) -> dict[str, BuiltDevice]:
    path = tmp_path_factory.mktemp("generics") / "panel.py"
    path.write_text(GENERICS, encoding="utf-8")
    return {d.tag: d for d in ferrule.build(ferrule.record(path)).devices}


def labels(device: BuiltDevice) -> dict[str, tuple[str, ...]]:
    """Return the pins of each part of *device*, and under "" the pins that are in no part."""
    found = {part.name: part.pins for part in device.parts}
    loose = tuple(pin for pin in device.points if not any(pin in p for p in found.values()))
    return found | ({"": loose} if loose else {})


@pytest.mark.parametrize("tag", STANDARD)
def test_a_generic_type_carries_the_standard_markings(
    generics: dict[str, BuiltDevice], tag: str
) -> None:
    assert labels(generics[tag]) == STANDARD[tag]


def test_only_the_labels_of_a_standard_are_confirmed(tmp_path: Path) -> None:
    # No source in the repo confirms the labels of Breaker and Fuse, which Sam chose, or those
    # of HMI and Thermocouple, which follow maker practice.
    path = tmp_path / "panel.py"
    path.write_text(GENERICS, encoding="utf-8")
    project = ferrule.record(path)
    unconfirmed = {
        tag: sorted(n for n, p in project.device(tag).pins.items() if not p.confirmed)
        for tag in STANDARD
    }
    assert unconfirmed == {
        "CB1": ["1", "2", "3", "4", "5", "6"],
        "FU1": ["1", "2"],
        "R1": [],
        "LS1": [],
        "TS1": [],
        "TH1": ["+", "-"],
        "HMI1": ["+", "-", "ETH", "FG"],
    }


@pytest.fixture(scope="module")
def tumbler() -> dict[str, BuiltDevice]:
    built = ferrule.build(ferrule.record(TUMBLER), lock=Path("no-such-folder") / "ferrule.lock")
    return {d.tag: d for d in built.devices}


@pytest.mark.parametrize("tag", TUMBLER_PRINTS)
def test_a_stand_in_of_tumbler_changes_only_the_labels_of_its_type(
    generics: dict[str, BuiltDevice], tumbler: dict[str, BuiltDevice], tag: str
) -> None:
    device = tumbler[tag]
    generic_tag, printed = TUMBLER_PRINTS[tag]
    generic = generics[generic_tag]
    assert labels(device) == printed
    assert [(p.name, p.role, p.symbol) for p in device.parts] == [
        (p.name, p.role, p.symbol) for p in generic.parts
    ]
    assert (device.drawn_as, device.moves) == (generic.drawn_as, generic.moves)
