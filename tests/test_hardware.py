"""The type catalog in ferrule.hardware, and what `from ferrule import *` imports."""

from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest

import ferrule
import ferrule.hardware
from ferrule import Device

FOLDER = Path(ferrule.hardware.__file__).parent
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
