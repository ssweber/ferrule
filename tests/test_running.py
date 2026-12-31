"""Which coils have power in a situation, and where their contacts then stand: `Running.settle()`."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_circuit import model_of

from ferrule.running import OFF, ON, Running, Unsettled

HEAD = """\
from ferrule import *
from ferrule.hardware.generic import *
from ferrule.parts import Input, Load, Through

class Plc(PlcModule):
    logic = Load("24V", Return("0V"), default=True)
    x1 = Input("X1")
    y1 = Through("V1", "Y1", symmetric=True)

class Station(Selector):
    ready = Input("RDY")

X, N = Rail.supply("X", "N", volts="120vac")
with Location("Panel"):
    PB1 = Pushbutton("PB1", contacts="NO")
    PB2 = Pushbutton("PB2", contacts="NC")
    CR1 = ControlRelay("CR1", contacts="NO NO NC")
    CR2 = ControlRelay("CR2", contacts="NO NC")
    CR3 = ControlRelay("CR3", contacts="NO NC")
    SS1, SR1 = SoftStarter("SS1"), SafetyRelay("SR1")
    PLC1 = Plc("PLC1").pin("V1", X)
    HS1 = Station("HS1", positions="HAND AUTO", contacts="HAND AUTO")
    OL1, PL1 = Overload("OL1"), PilotLight("PL1")

with Sheet("Control"), power(X, ret=N):
"""


class Panel:
    """The drawing with *rows*, and its movers by the tag of the device."""

    def __init__(self, folder: Path, *rows: str) -> None:
        text = HEAD + "".join(f"    {row}\n" for row in rows)
        self.running = Running(model_of(folder, text))
        self.movers = {pole.rec.tag: pole.throw[0] for pole in self.running.circuit.poles}

    def settle(self, **at: frozenset[int]) -> dict[str, frozenset[int] | None]:
        """Return where each device stands after the ones in *at* start there. None is anywhere."""
        after = self.running.settle({self.movers[tag]: x for tag, x in at.items()})
        return {tag: after.get(mover) for tag, mover in self.movers.items()}


CHAIN = (
    "with wire(PB1): load(CR1)",
    "with wire(CR1.contact[1]): load(CR2)",
    "with wire(CR2): load(CR3)",
    "with wire(CR3): load(PL1)",
)


def test_a_chain_of_relays_follows_the_button(tmp_path: Path) -> None:
    panel = Panel(tmp_path, *CHAIN)
    rest = dict.fromkeys(("CR1", "CR2", "CR3"), OFF)
    pressed = panel.settle(PB1=ON, **rest)
    assert pressed == dict.fromkeys(("PB1", "CR1", "CR2", "CR3"), ON)
    released = panel.settle(PB1=OFF, CR1=ON, CR2=ON, CR3=ON)
    assert released == {"PB1": OFF, **rest}


def test_a_mover_that_the_situation_leaves_out_stays_free(tmp_path: Path) -> None:
    panel = Panel(tmp_path, *CHAIN)
    # Each relay may have power, and nothing says that one has it.
    assert panel.settle() == dict.fromkeys(("PB1", "CR1", "CR2", "CR3"), None)
    # A free relay that surely has no power drops, and so do the ones after it.
    assert panel.settle(PB1=OFF) == dict.fromkeys(("PB1", "CR1", "CR2", "CR3"), OFF)
    assert panel.settle(PB1=ON) == {"PB1": ON, "CR1": None, "CR2": None, "CR3": None}


def test_a_seal_in_keeps_the_relay_on_until_the_stop_button(tmp_path: Path) -> None:
    panel = Panel(
        tmp_path,
        "with wire(PB2.nc, Or(PB1, CR1.contact[1])): load(CR1)",
    )
    assert panel.settle(PB1=OFF, PB2=OFF, CR1=OFF)["CR1"] == OFF
    assert panel.settle(PB1=ON, PB2=OFF, CR1=OFF)["CR1"] == ON
    assert panel.settle(PB1=OFF, PB2=OFF, CR1=ON)["CR1"] == ON
    # PB2 has an NC contact, so it is open while somebody presses it.
    assert panel.settle(PB1=OFF, PB2=ON, CR1=ON)["CR1"] == OFF


def test_a_relay_that_a_trip_turns_on_drops_the_relays_after_it(tmp_path: Path) -> None:
    panel = Panel(
        tmp_path,
        "with wire(OL1.trip.no): load(CR1)",
        "with wire(CR1.nc): load(CR2)",
        "with wire(CR2): load(CR3)",
        "with wire(CR3): load(PL1)",
    )
    ready = {"CR1": OFF, "CR2": ON, "CR3": ON}
    assert panel.settle(OL1=OFF, **ready) == {"OL1": OFF, **ready}
    assert panel.settle(OL1=ON, **ready) == {"OL1": ON, "CR1": ON, "CR2": OFF, "CR3": OFF}


@pytest.mark.parametrize(
    ("tag", "rows", "off"),
    [
        (
            "SS1",
            ["load(SS1)", "with wire(PB1): sense(SS1.start)", "with wire(SS1.run): load(PL1)"],
            OFF,
        ),
        (
            "SR1",
            ["load(SR1)", "with wire(PB1): sense(SR1.s12)", "with wire(SR1.out1): load(PL1)"],
            OFF,
        ),
        # The build knows no program, so only the supply of a PLC moves its outputs.
        (
            "PLC1",
            ["sense(PLC1.x1)", "with wire(PB1): load(PLC1)", "with wire(PLC1.y1): load(PL1)"],
            OFF,
        ),
        (
            "PLC1",
            ["with wire(PB1): sense(PLC1.x1)", "load(PLC1)", "with wire(PLC1.y1): load(PL1)"],
            None,
        ),
        # No position of a lever opens all its contacts.
        (
            "HS1",
            ["with wire(PB1): sense(HS1.ready)", "with wire(HS1.hand): load(PL1)"],
            frozenset(),
        ),
    ],
    ids=["soft starter", "safety relay", "supply of a PLC", "input of a PLC", "lever"],
)
def test_the_contacts_of_a_device_that_loses_an_input_or_its_supply(
    tmp_path: Path, tag: str, rows: list[str], off: frozenset[int] | None
) -> None:
    panel = Panel(tmp_path, *rows)
    assert panel.settle(PB1=ON)[tag] is None
    assert panel.settle(PB1=OFF)[tag] == off


def test_two_relays_that_chase_each_other_are_an_error(tmp_path: Path) -> None:
    panel = Panel(
        tmp_path,
        "with wire(CR2.nc): load(CR1)",
        "with wire(CR1.nc): load(CR2)",
        "with wire(PB1): load(CR3)",
        "with wire(CR3): load(PL1)",
    )
    # Both relays are off, so both turn on. Then each one takes the power from the other.
    # CR3 turns on once and stays on, so the error doesn't name it.
    with pytest.raises(Unsettled, match="never rest: CR1, CR2$"):
        panel.settle(PB1=ON, CR1=OFF, CR2=OFF, CR3=OFF)
    # With one relay on, the other one stays off.
    assert panel.settle(PB1=ON, CR1=ON, CR2=OFF, CR3=OFF)["CR2"] == OFF
    # While both are free, either one may have power.
    assert panel.settle(PB1=ON)["CR1"] is None


def test_a_held_mover_does_not_follow_its_coil(tmp_path: Path) -> None:
    running = Panel(tmp_path, *CHAIN).running
    button, first, second, third = (pole.throw[0] for pole in running.circuit.poles)
    at = running.settle({button: OFF, first: ON}, {first})
    assert at == {button: OFF, first: ON}
    assert running.settle({button: OFF}, {first}) == {button: OFF}
    assert running.settle({button: OFF}) == dict.fromkeys((button, first, second, third), OFF)


def test_a_relay_whose_coil_no_source_can_reach_stays_where_it_stands(tmp_path: Path) -> None:
    # Its coil may get power from a place that the drawing doesn't show.
    panel = Panel(tmp_path, "with wire(CR1.contact[1]): load(PL1)")
    assert panel.settle(CR1=OFF) == {"CR1": OFF}
    assert panel.settle(CR1=ON) == {"CR1": ON}
