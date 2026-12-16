"""`line_of` finds the line of a class body that states a fact, such as `part = "X-1"`."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

from ferrule.carets import line_of
from ferrule.findings import Where

SOURCE = """from dataclasses import dataclass


class Plain:
    part = "X-1"
    volts = "24vdc"


@dataclass
class Fields:
    amps: float = 5


class Outer:
    part = "O-1"

    class Inner:
        part = "I-1"
        volts = "12vdc"
"""


@pytest.fixture
def module(tmp_path: Path) -> Iterator[ModuleType]:
    file = tmp_path / "lineofparts.py"
    file.write_text(SOURCE, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("lineofparts", file)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    sys.modules["lineofparts"] = loaded
    spec.loader.exec_module(loaded)
    yield loaded
    del sys.modules["lineofparts"]


def spot(where: Where | None) -> tuple[int, int, int | None]:
    assert where is not None
    return where.line, where.col, where.length


def test_a_plain_class_gives_the_line_and_span_of_the_name(module: ModuleType) -> None:
    assert spot(line_of(module.Plain, "part")) == (5, 5, 4)
    assert spot(line_of(module.Plain, "volts")) == (6, 5, 5)
    where = line_of(module.Plain, "part")
    assert where is not None and where.file == module.__file__


def test_an_annotated_field_of_a_dataclass_is_found(module: ModuleType) -> None:
    assert spot(line_of(module.Fields, "amps")) == (11, 5, 4)


def test_a_nested_class_gives_its_own_line(module: ModuleType) -> None:
    assert spot(line_of(module.Outer.Inner, "part")) == (18, 9, 4)
    assert spot(line_of(module.Outer, "part")) == (15, 5, 4)


def test_a_name_not_assigned_in_the_body_gives_none(module: ModuleType) -> None:
    assert line_of(module.Fields, "part") is None
    # Inner states volts in Outer's body, but Outer doesn't.
    assert line_of(module.Outer, "volts") is None
    assert line_of(module.Plain, "define") is None


def test_a_class_whose_source_cant_be_read_gives_none(module: ModuleType) -> None:
    Path(str(module.__file__)).unlink()
    assert line_of(module.Plain, "part") is None
    made = type("Made", (), {"part": "M-1", "__module__": "nosuchmodule"})
    assert line_of(made, "part") is None
