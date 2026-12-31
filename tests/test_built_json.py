from __future__ import annotations

import json
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import pytest
from test_same_answer import DECLARED, PLC, SHIPPED, written

import ferrule
from ferrule.built import BuiltDevice
from ferrule.hardware import generic


def device_types(devices: Sequence[BuiltDevice]) -> set[str]:
    return {device.type for device in devices} | {
        kind for device in devices for kind in device_types(device.fitted)
    }


@pytest.mark.parametrize("name", sorted(SHIPPED.keys() & set(generic.__all__)))
def test_generic_device_is_json_ready(tmp_path: Path, name: str) -> None:
    declaration = DECLARED.get(name, f'{name}("X1")')
    if name == "MechInterlock":
        declaration = 'MechInterlock("X1").mount(Contactor("C100"), Contactor("C101"))'
    source = written(f"{PLC}X1 = {declaration}\n", "pass")
    project = ferrule.record(tmp_path / "panel.py", source=source)
    assert project.findings == []
    built = ferrule.build(project)
    assert name in device_types(built.devices)
    data = json.loads(json.dumps(built.as_dict(), allow_nan=False))
    assert data["project"] == built.project


@pytest.mark.parametrize(
    ("way", "text", "low", "high", "unit"),
    [
        ("on", "5 s", "5", "5", "s"),
        ("off", "1.50-3.0 s", "1.50", "3.0", "s"),
        ("on", "0.00000010 h", "0.00000010", "0.00000010", "h"),
        (
            "off",
            "123456789012345678.123456789 s",
            "123456789012345678.123456789",
            "123456789012345678.123456789",
            "s",
        ),
    ],
)
def test_timer_delay_is_a_number_in_json(
    tmp_path: Path, way: str, text: str, low: str, high: str, unit: str
) -> None:
    source = f"""\
from ferrule import *
from ferrule.hardware.generic import *
Project("T")
P, M = Rail.supply("P", neutral="M", volts="24vdc")
with Location("Panel"):
    TR1 = TimerRelay("TR1", {way}_delay="{text}")
    R1 = ControlRelay("R1").spare("contact")
with Sheet("A"):
    with power(P, ret=M):
        load(TR1)
        with wire(TR1.no): load(R1)
"""
    built = ferrule.build(ferrule.record(tmp_path / "panel.py", source=source))
    timer = next(device for device in built.devices if device.tag == "TR1")
    delay = next(part.delay for part in timer.parts if part.delay is not None)
    data = json.loads(json.dumps(built.as_dict(), allow_nan=False))
    voltage = next(rail["voltage"] for rail in data["rails"] if rail["name"] == "P")
    assert voltage == {"low": 24.0, "high": 24.0, "ac": False, "dc": True}
    assert type(voltage["low"]) is float and type(voltage["high"]) is float
    device = next(device for device in data["devices"] if device["tag"] == "TR1")
    delays = [part["delay"] for part in device["parts"] if part["delay"] is not None]
    expected = {"way": way, "low": float(low), "high": float(high), "unit": unit}
    assert delays and all(value == expected for value in delays)
    assert all(type(value[end]) is float for value in delays for end in ("low", "high"))
    assert isinstance(delay.low, Decimal) and isinstance(delay.high, Decimal)
    assert (delay.low, delay.high) == (Decimal(low), Decimal(high))
