"""The walk over the poles of a drawing, `ferrule.circuit.Circuit.flood()`."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

import ferrule
from ferrule.built import BuiltProject
from ferrule.circuit import Circuit, Pole, PoleKey, poles_of, same_pins
from ferrule.connect import collect
from ferrule.lock import read_lock
from ferrule.model import Model
from ferrule.project import DeviceRec
from ferrule.resolve import resolve

# The first pole of R1 and that of R2 have the same two pins as a resistor.
DEVICES = """\
from ferrule import *
from ferrule.device import Device
from ferrule.parts import Contact, Resistance

class Bridged(Device):
    contact = Contact(no=[("1", "2"), ("3", "4")], nc=("5", "6"))
    bleeder = Resistance("2", "1")

with Location("Panel"):
    R1, R2 = Bridged("R1"), Bridged("R2")
"""
R1, R2 = ferrule.record("panel.py", source=DEVICES).devices


def pole(a: int, b: int, device: DeviceRec = R1) -> Pole:
    return Pole(PoleKey(device, "contact", 0), (a, b), frozenset({10 * a, 10 * b}))


# Points 0 and 4 have a source. The poles join 0-1-2-4, 1-3 and 3-2, so 1, 2 and 3 are a loop.
POLES = (pole(0, 1), pole(1, 2, R2), pole(2, 4), pole(1, 3), pole(3, 2))
CIRCUIT = Circuit(POLES, frozenset({0, 4}))
L1, N = frozenset({"L1"}), frozenset({"N"})


@pytest.mark.parametrize(
    ("starts", "closed", "found"),
    [
        # Each point gets the labels of both starts, and no label enters a point with a source.
        ({0: L1, 4: N}, None, {0: L1, 4: N, 1: L1 | N, 2: L1 | N, 3: L1 | N}),
        ({0: L1}, None, {0: L1, 1: L1, 2: L1, 3: L1}),
        # A start with no source of its own keeps its label, and gets those of the others.
        ({0: L1, 2: N}, None, {0: L1, 1: L1 | N, 2: L1 | N, 3: L1 | N}),
        # A start with no label is a start all the same.
        ({3: frozenset()}, None, dict.fromkeys((1, 2, 3), frozenset())),
        ({}, None, {}),
        ({0: L1, 4: N}, lambda x: x.ends != (0, 1), {0: L1, 4: N, 1: N, 2: N, 3: N}),
        ({0: L1}, lambda _: False, {0: L1}),
    ],
)
def test_a_flood_carries_the_labels_of_its_starts(
    starts: dict[int, frozenset[str]],
    closed: Callable[[Pole], bool] | None,
    found: dict[int, frozenset[str]],
) -> None:
    before = dict(starts)
    each = CIRCUIT.flood(starts) if closed is None else CIRCUIT.flood(starts, closed)
    assert each == found
    assert starts == before


def test_a_pole_that_is_open_carries_nothing() -> None:
    one_way = Circuit(POLES[:2], frozenset({0}))
    assert one_way.reached() == {0, 1, 2}
    assert one_way.reached({PoleKey(R2, "contact", 0)}) == {0, 1}
    assert one_way.powered({2})
    assert not one_way.powered({2}, {PoleKey(R2, "contact", 0)})


def test_a_key_finds_its_pole_on_the_device() -> None:
    keys = poles_of(R1, ["contact"], nc=True)
    assert keys == [PoleKey(R1, "contact", place) for place in range(3)]
    assert [(key.nc, *(pin.name for pin in key.pins)) for key in keys] == [
        (False, "1", "2"),
        (False, "3", "4"),
        (True, "5", "6"),
    ]
    assert poles_of(R1, ["contact"]) == keys[:2]
    # The same pole of another device has another key.
    assert not {*keys} & {*poles_of(R2, ["contact"], nc=True)}


def test_poles_on_the_same_two_pins_go_together() -> None:
    contact, bleeder = PoleKey(R1, "contact", 0), PoleKey(R1, "bleeder", 0)
    assert same_pins([contact]) == same_pins([bleeder]) == {contact, bleeder}
    assert same_pins([PoleKey(R1, "contact", 1)]) == {PoleKey(R1, "contact", 1)}


def model_of(tmp_path: Path, text: str) -> Model:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    project = ferrule.record(path)
    return resolve(project, collect(project), read_lock(None))


def test_the_circuit_lists_the_poles_between_two_points(tmp_path: Path) -> None:
    model = model_of(
        tmp_path,
        """\
from ferrule import *
from ferrule.hardware.generic import *

L1, N = Rail.supply("L1", "N", volts="120vac")
with Location("Panel"):
    CR1, LT1 = ControlRelay("CR1", contacts="NC NO"), PilotLight("LT1")

with Sheet("Control"), power(L1, ret=N):
    with wire(CR1.nc):  load(LT1)
    load(CR1)
""",
    )
    circuit = Circuit.of(model)
    # The NO contact has no wire, so it lies between no points.
    (only,) = circuit.poles
    assert (only.rec.tag, only.key.nc) == ("CR1", True)
    assert {model.point_of[node] for node in only.nodes} == set(only.ends)
    assert {model.points[at].name for at in circuit.sources} == {"L1", "N"}
    # Every check reads the same circuit.
    assert Circuit.of(model) is circuit


# A contact on the two pins of the switch itself.
SWITCHED = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Contact, Main, Through

@dataclass(kw_only=True)
class Bridged(Device):
    main: bool = Main()
    switch = Through("1", "2", {switch})
    aux = Contact(no=("1", "2"))

L1, N = Rail.supply("L1", "N", volts="120vac")
with Location("Panel"):
    DS1 = Bridged("DS1"{main})
    LT1 = PilotLight("LT1")

with Sheet("Control"), power(L1, ret=N):
    with wire(DS1.switch):  load(LT1)
"""


def built_of(tmp_path: Path, text: str) -> BuiltProject:
    path = tmp_path / "panel.py"
    path.write_text(text, encoding="utf-8")
    return ferrule.build(ferrule.record(path))


def test_a_main_switch_opens_with_the_contact_on_its_own_pins(tmp_path: Path) -> None:
    text = SWITCHED.format(switch='symbol="disconnect"', main=", main=True")
    # Only the wire ahead of the switch keeps its supply while the switch is open, so only it is orange.
    assert [wire.color for wire in built_of(tmp_path, text).wires] == ["RED", "RED", "ORG"]


def test_a_breaker_opens_with_the_contact_on_its_own_pins(tmp_path: Path) -> None:
    text = SWITCHED.format(switch='protects="breaker", symbol="breaker"', main="")
    said = [str(f.message) for f in built_of(tmp_path, text).findings if f.code == "rating-missing"]
    # The build must not say that the lamp keeps a supply while the breaker is open.
    assert said and not any("keeps a supply" in each for each in said)
