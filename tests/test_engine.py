"""What has power while every contact stands somewhere, and where one move ends: `ferrule.engine`."""

from __future__ import annotations

import random
import re
from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest
from test_circuit import model_of

import ferrule
from ferrule.circuit import At
from ferrule.connect import collect
from ferrule.engine import OFF, ON, Ask, Engine, Unsettled, mover_of
from ferrule.lock import read_lock
from ferrule.model import Model
from ferrule.parts import Load
from ferrule.resolve import resolve

ROOT = Path(__file__).resolve().parent.parent

HEAD = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import *

class Plc(PlcModule):
    logic = Load("24V", Return("0V"), default=True)
    c1 = Pin("C1")
    x1 = Input("X1")
    inputs = Group("x1", common="C1")
    y1 = Through("V1", "Y1", symmetric=True)
    y2 = Through("V1", "Y2", symmetric=True)
    ao1 = Source("I1", address="AO1")
    ao2 = Source("I2", signal="4..20ma")
class Card(PlcModule):
    logic = Bus("cpu", "logic")
    y1 = Through("V1", "Y1")
    fuse = Through("F1", "F2", protects="fuse")
@dataclass(kw_only=True)
class Hmi(Selector):
    cpu: Device | None = Host()
    logic = Load("24V", Return("0V"), default=True)
class Brick(Device):
    logic = Load("24V", Return("0V"), default=True)
    y1 = Through("V1", "Y1", symmetric=True)
    outputs = Group("y1", common="V1")
class Reader(Device):
    zero = Return("0V")
    x1 = Input("X1", default=True)
class Vfd(Drive):
    west = "R/L1 S/L2 T/L3 PE F1 F2"
    east = "U/T1 V/T2 W/T3 RUN R1A R1C R2B R2C"
    fan = Load("F1", Return("F2"))
    run = Input("RUN")
    ready = Contact(no=("R1A", "R1C"))
    fault = Contact(nc=("R2B", "R2C"))
class Started(TimerRelay):
    start = Input("B1")
class Family(Device):
    power = Load("1", Return("2"), default=True)
    out = Contact(no=("3", "4"), symbol="prox", solid_state=True, position=1)
class RestatedHeld(LimitSwitch):
    contact = Contact(no=("13", "14"), symbol="limit_switch_held")
class RestatedPlain(HeldLimitSwitch):
    contact = Contact(no=("13", "14"), symbol="limit_switch")
class Wound(Motor):
    windings = Load(("U1", "U2"), ("V1", "V2"), ("W1", "W2"), symbol="motor_3ph", circuit="power")
class NineLeads(Motor):
    windings = Load(*(f"T{n}" for n in range(1, 10)), symbol="motor_3ph", circuit="power")
    links = (("T4", "T7"), ("T5", "T8"), ("T6", "T9"))

L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
W1, W2, W3, WN = Rail.supply("W1", "W2", "W3", neutral="WN", volts="480y/277vac")
A1, A2, A3 = Rail.supply("A1", "A2", "A3")
X, N = Rail.supply("X", neutral="N", volts="120vac")
P, M = Rail.supply("P", "M", volts="24vdc")
"""

LAMPS = "PL1, PL2, PL3 = PilotLight('PL1'), PilotLight('PL2'), PilotLight('PL3')"
BUTTONS = "PB1, PB2 = Pushbutton('PB1', contacts='NO'), Pushbutton('PB2', contacts='NC')"
RELAYS = "CR1, CR2, CR3 = [ControlRelay(f'CR{n}', contacts='NO NO NC') for n in (1, 2, 3)]"
HEATERS = "H1, H2, H3, H4 = [HeatingElement(f'H{n}') for n in (1, 2, 3, 4)]"


class Panel:
    """A drawing at rest. Its verbs name a device by its tag, or a part of it, as in `PLC1.y1`."""

    def __init__(self, model: Model) -> None:
        self.engine = Engine(model)
        self.devices = {rec.tag: rec for rec in model.project.devices}
        self.at = self.engine.rest()

    def _part(self, name: str, first: type[Load] | None = None) -> Ask:
        """Return the part that *name* names. A tag alone names the first part with a mover, or load."""
        tag, _, part = name.partition(".")
        rec = self.devices[tag]
        named = (x for x in rec.parts if first is None or isinstance(rec.parts[x], first))
        return rec, part or next(x for x in named if first or mover_of(rec, x) in self.at)

    def _move(self, at: At) -> None:
        self.at = self.engine.settle(at)

    def flip(self, *names: str) -> None:
        """Move the devices to their other position, all at the same moment."""
        movers = [mover_of(*self._part(name)) for name in names]
        self._move({**self.at, **{x: ON if self.at[x] == OFF else OFF for x in movers}})

    def press(self, name: str) -> None:
        self.flip(name)
        self.flip(name)

    def set(self, name: str, place: int) -> None:
        self._move({**self.at, mover_of(*self._part(name)): frozenset({place})})

    def wait(self) -> None:
        self.at = self.engine.wait(self.at)

    def on(self, name: str) -> bool:
        return self.engine.on(self._part(name, Load), self.at)

    def lit(self) -> str:
        """Return the tag of each lamp, heater, motor and relay that is on."""
        return " ".join(
            tag for tag in self.devices if re.match(r"(PL|H|MTR|CR)\d", tag) and self.on(tag)
        )


@pytest.fixture
def panel(tmp_path: Path) -> Callable[..., Panel]:
    """Return a function that makes a panel from the lines of its devices and its rows."""

    def make(*lines: str, allowed: tuple[str, ...] = ()) -> Panel:
        text = drawing(*lines)
        model = model_of(tmp_path, text)
        found = ferrule.build(ferrule.record(tmp_path / "panel.py")).findings
        # A small drawing leaves out the earth of a motor, and devices that it doesn't need.
        allowed += ("device-unused", "unconnected-pin")
        assert not [x.message for x in found if x.level == "error" and x.code not in allowed]
        return Panel(model)

    return make


def drawing(*lines: str) -> str:
    """Return a drawing with *lines*. The lines that declare devices come before the rows."""
    kinds = [bool(re.match(r"with |\w+\.pin\(", line)) for line in lines]
    devices, rows = (
        "".join(f"    {line}\n" for line, kind in zip(lines, kinds, strict=True) if kind == want)
        for want in (False, True)
    )
    return f'{HEAD}with Location("Panel"):\n{devices}with Sheet("One"):\n{rows}'


Make = Callable[..., Panel]


# ── the state at the start ──────────────────────────────────────────────


@pytest.mark.parametrize(
    ("device", "part", "on"),
    [
        ('Pushbutton("S1", contacts="NO")', "S1", False),
        ('Pushbutton("S1", contacts="NC")', "S1.nc", True),
        ('EStop("S1")', "S1.nc", True),
        ('LimitSwitch("S1")', "S1.no", False),
        ('LimitSwitch("S1")', "S1.nc", True),
        ('HeldLimitSwitch("S1")', "S1.no", True),
        ('HeldLimitSwitch("S1")', "S1.nc", False),
        ('RestatedHeld("S1")', "S1", True),
        ('RestatedPlain("S1")', "S1", False),
        ('Selector("S1", positions="HAND OFF AUTO", contacts="HAND AUTO")', "S1.hand", False),
        ('Selector("S1", positions="HAND OFF AUTO", contacts="HAND AUTO")', "S1.off_auto", True),
        ('Selector("S1", positions="HAND AUTO", contacts="HAND AUTO")', "S1.hand", True),
        ('Selector("S1", positions="HAND AUTO", contacts="HAND", spring="HAND")', "S1.hand", False),
        ('Breaker("S1", poles=1)', "S1", True),
        ('Fuse("S1")', "S1", True),
        ('Overload("S1")', "S1.trip.nc", True),
        ('Overload("S1")', "S1.trip.no", False),
        ('Resistor("S1")', "S1", True),
        ('LoopTransmitter("S1")', "S1", True),
        ('ControlRelay("S1", contacts="NO NC").spare("coil")', "S1", False),
        ('ControlRelay("S1", contacts="NO NC").spare("coil")', "S1.nc", True),
        ('Plc("S1").pin({"24V": P, "0V": M})', "S1.y1", False),
        ('Brick("S1").pin({"24V": P, "0V": M})', "S1.y1", False),
        ('Card("S1", cpu=Plc("PLC1").pin({"24V": P, "0V": M}))', "S1.fuse", True),
    ],
)
def test_a_device_starts_as_the_page_draws_it(
    panel: Make, device: str, part: str, on: bool
) -> None:
    made = panel(f"S1 = {device}", LAMPS, f"with power(X, ret=N), wire({part}): load(PL1)")
    assert made.on("PL1") is on


def test_the_coils_settle_before_the_first_move(panel: Make) -> None:
    made = panel(
        RELAYS,
        LAMPS,
        "with power(X, ret=N): load(CR1)",
        "with power(X, ret=N), wire(CR1.contact[1]): load(CR2)",
        "with power(X, ret=N), wire(CR2.contact[1]): load(PL1)",
        "with power(X, ret=N), wire(CR2.nc): load(PL2)",
    )
    assert made.lit() == "CR1 CR2 PL1"


# ── what power moves, and what only a test moves ────────────────────────


def test_a_seal_in_holds_after_the_start_button_is_let_go(panel: Make) -> None:
    made = panel(
        BUTTONS,
        RELAYS,
        "with power(X, ret=N), wire(PB2.nc, Or(PB1, CR1.contact[1])): load(CR1)",
    )
    assert not made.on("CR1")
    made.press("PB1")
    assert made.on("CR1")
    made.press("PB2")
    assert not made.on("CR1")


def test_the_main_switch_drops_the_seal_in(panel: Make) -> None:
    made = panel(
        BUTTONS,
        'M1, OL1, MTR1 = Contactor("M1", aux="NO"), Overload("OL1"), Motor("MTR1")',
        'DS1, T1 = Disconnect("DS1", main=True), Transformer("T1", primary="480vac", secondary="120vac")',
        "with power(L1, L2, L3), wire(DS1) as (A, B, C): ...",
        "with power(A, B, C), wire(M1, OL1): load(MTR1)",
        "with power(A, B): load(T1)",
        "with power(T1.x1, ret=T1.x2), wire(OL1.trip.nc, Or(PB1, M1.aux)): load(M1)",
    )
    made.press("PB1")
    assert made.on("MTR1")
    made.flip("DS1")
    assert not made.on("MTR1")
    made.flip("DS1")
    assert not made.on("MTR1")
    made.press("PB1")
    assert made.on("MTR1")
    # The trip contacts stay tripped until somebody resets them.
    made.flip("OL1.trip")
    assert not made.on("MTR1")
    made.flip("OL1.trip")
    assert not made.on("MTR1")


PLC = 'PLC1 = Plc("PLC1").pin({"0V": M})'


def test_a_plc_output_stands_where_the_test_put_it_while_the_plc_has_power(panel: Make) -> None:
    made = panel(
        BUTTONS,
        LAMPS,
        PLC,
        "with power(P), wire(PB2.nc): load(PLC1)",
        "with power(X, ret=N), wire(PLC1.y1): load(PL1)",
        "with power(X, ret=N), wire(PLC1.y2): load(PL2)",
        "with power(PLC1.ao1, ret=M): load(PL3)",
        "with power(PLC1.ao2, ret=M): load(CR1)",
        RELAYS,
    )
    assert made.lit() == ""
    made.flip("PLC1.ao2")
    assert made.lit() == "CR1"
    made.flip("PLC1.ao2")
    made.flip("PLC1.y1", "PLC1.ao1")
    assert made.lit() == "PL1 PL3"
    made.flip("PB2")
    assert made.lit() == ""
    # An output of a dead PLC does nothing, and moves all the same.
    made.flip("PLC1.y2")
    assert made.lit() == ""
    made.flip("PB2")
    assert made.lit() == "PL1 PL2 PL3"


def test_a_card_gets_its_power_through_the_plc(panel: Make) -> None:
    made = panel(
        BUTTONS,
        LAMPS,
        PLC,
        'DO1 = Card("DO1", cpu=PLC1)',
        "with power(P), wire(PB2.nc): load(PLC1)",
        "with power(X, ret=N), wire(DO1.y1): load(PL1)",
    )
    made.flip("DO1.y1")
    assert made.on("PL1")
    made.flip("PB2")
    assert not made.on("PL1")


def test_an_output_of_a_dead_plc_that_is_no_module_is_open(panel: Make) -> None:
    made = panel(
        BUTTONS,
        LAMPS,
        'PLC1 = Brick("PLC1").pin("0V", M)',
        "with power(P), wire(PB2.nc): load(PLC1)",
        "with power(X, ret=N), wire(PLC1.y1): load(PL1)",
    )
    made.flip("PLC1.y1")
    assert made.on("PL1")
    made.flip("PB2")
    assert not made.on("PL1")


def test_a_drive_runs_when_the_test_says_so_and_it_has_power(panel: Make) -> None:
    made = panel(
        BUTTONS,
        LAMPS,
        'DS1, VFD1, MTR1 = Disconnect("DS1"), Vfd("VFD1"), Motor("MTR1")',
        "with power(L1, L2, L3), wire(DS1): load(VFD1)",
        "with power(VFD1.output): load(MTR1)",
        "with power(P), wire(PB1): sense(VFD1.run)",
        # Only the input of the drive makes its outputs live, and not the supply of its fan.
        "with power(X, ret=N), wire(PB2.nc): load(VFD1.fan)",
        "with power(X, ret=N), wire(VFD1.ready): load(PL1)",
        "with power(X, ret=N), wire(VFD1.fault.nc): load(PL2)",
    )
    # The parameters of the drive aren't in the drawing, so its RUN input moves nothing.
    made.flip("PB1")
    assert made.lit() == "PL2"
    made.flip("VFD1.output", "VFD1.ready", "VFD1.fault")
    assert made.lit() == "PL1 MTR1"
    made.flip("PB2")
    assert made.lit() == "PL1 MTR1"
    # The relays of a dead drive drop, so the NC contact closes.
    made.flip("DS1")
    assert made.lit() == "PL2"
    made.flip("DS1")
    assert made.lit() == "PL1 MTR1"


def test_a_drive_on_one_phase_needs_no_spare_lead(panel: Make) -> None:
    made = panel(
        'DS1, VFD1, MTR1 = Disconnect("DS1").spare("3..6"), Vfd("VFD1").spare("T/L3"), Motor("MTR1")',
        "with power(L1), wire(DS1) as A: ...",
        'VFD1.pin({"R/L1": A, "S/L2": L2})',
        "with power(VFD1.output): load(MTR1)",
    )
    made.flip("VFD1.output")
    assert made.on("MTR1")
    made.flip("DS1")
    assert not made.on("MTR1")


def test_a_lever_stays_where_somebody_put_it(panel: Make) -> None:
    made = panel(
        LAMPS,
        'S1 = Selector("S1", positions="HAND OFF AUTO", contacts="HAND AUTO")',
        "with power(X, ret=N), wire(S1.hand): load(PL1)",
        "with power(X, ret=N), wire(S1.auto): load(PL2)",
        "with power(X, ret=N), wire(S1.off_auto): load(PL3)",
    )
    seen = [made.lit()]
    for place in (0, 1, 2):
        made.set("S1", place)
        seen.append(made.lit())
    assert seen == ["PL3", "PL1", "PL3", "PL2 PL3"]


def test_a_lever_of_a_module_without_a_supply_closes_no_contact(panel: Make) -> None:
    made = panel(
        LAMPS,
        BUTTONS,
        'HM1 = Hmi("HM1", positions="HAND AUTO", contacts="HAND AUTO")',
        "with power(X, ret=N), wire(PB2.nc): load(HM1)",
        "with power(X, ret=N), wire(HM1.hand): load(PL1)",
        "with power(X, ret=N), wire(HM1.auto): load(PL2)",
    )
    assert made.lit() == "PL1"
    made.flip("PB2")
    assert made.lit() == ""
    made.set("HM1", 1)
    assert made.lit() == ""
    made.flip("PB2")
    assert made.lit() == "PL2"


def test_the_speed_switch_follows_its_motor(panel: Make) -> None:
    made = panel(
        LAMPS,
        'DS1, MTR1 = Disconnect("DS1"), Motor("MTR1", speed_switch="NO")',
        "with power(L1, L2, L3), wire(DS1): load(MTR1)",
        "with power(X, ret=N), wire(MTR1.speed): load(PL1)",
    )
    assert made.lit() == "PL1 MTR1"
    made.flip("DS1")
    assert made.lit() == ""


def test_a_soft_starter_closes_with_its_supply_and_its_start_input(panel: Make) -> None:
    made = panel(
        BUTTONS,
        'SS1, MTR1 = SoftStarter("SS1"), Motor("MTR1")',
        "with power(L1, L2, L3), wire(SS1): load(MTR1)",
        "with power(X, ret=N), wire(PB2.nc): load(SS1)",
        "with power(X), wire(PB1): sense(SS1.start)",
    )
    assert not made.on("MTR1")
    made.flip("PB1")
    assert made.on("MTR1")
    made.flip("PB2")
    assert not made.on("MTR1")


SAFETY = (
    BUTTONS,
    LAMPS,
    'ES1, SR1 = EStop("ES1", contacts="NC NC"), SafetyRelay("SR1")',
    "with power(X, ret=N): load(SR1)",
    "with power(SR1.s11): sense(SR1.s52)",
    "with power(SR1.s11), wire(ES1.contact[1].nc): sense(SR1.s12)",
    "with power(SR1.s21), wire(ES1.contact[2].nc): sense(SR1.s22)",
    "with power(X, ret=N), wire(SR1.out1): load(PL1)",
    "with power(X, ret=N), wire(SR1.aux.nc): load(PL2)",
)


def test_a_safety_relay_waits_for_its_reset_and_drops_by_itself(panel: Make) -> None:
    made = panel(*SAFETY, "with power(SR1.s11), wire(PB1): sense(SR1.reset)")
    assert made.lit() == "PL2"
    made.press("PB1")
    assert made.lit() == "PL1"
    made.flip("ES1")
    assert made.lit() == "PL2"
    made.press("PB1")
    assert made.lit() == "PL2"
    made.flip("ES1")
    assert made.lit() == "PL2"
    made.press("PB1")
    assert made.lit() == "PL1"


def test_a_safety_relay_with_no_reset_wired_comes_on_by_itself(panel: Make) -> None:
    made = panel(*SAFETY)
    assert made.lit() == "PL1"
    made.flip("ES1")
    assert made.lit() == "PL2"
    made.flip("ES1")
    assert made.lit() == "PL1"


def test_a_coil_between_two_others_in_series_moves_its_contacts(panel: Make) -> None:
    made = panel(
        RELAYS,
        LAMPS,
        TB,
        "with power(X, ret=TB[1]): load(CR1)",
        "with power(TB[1], ret=TB[2]): load(CR2)",
        "with power(TB[2], ret=N): load(CR3)",
        "with power(X, ret=N), wire(CR2.contact[1]): load(PL1)",
        allowed=("not-fed",),
    )
    assert made.on("PL1")


@pytest.mark.parametrize("contacts", ["NO", "NC"])
def test_the_output_of_a_dead_sensor_is_open(panel: Make, contacts: str) -> None:
    name = "PX1.nc" if contacts == "NC" else "PX1"
    made = panel(
        BUTTONS,
        LAMPS,
        f'PX1 = Sensor("PX1", contacts="{contacts}")',
        "with power(M), wire(PB2.nc) as A: ...",
        'PX1.pin("BU", A)',
        f"with power(P, ret=M), wire({name}): load(PL1)",
    )
    if contacts == "NO":
        made.flip("PX1.contact[1]")
    assert made.on("PL1")
    made.flip("PB2")
    assert not made.on("PL1")


def test_the_output_of_a_dead_sensor_is_open_when_its_contact_has_a_position(panel: Make) -> None:
    made = panel(
        BUTTONS,
        LAMPS,
        'PX1 = Family("PX1")',
        "with power(P, ret=M), wire(PB2.nc): load(PX1)",
        "with power(P, ret=M), wire(PX1.out): load(PL1)",
    )
    made.flip("PX1.out")
    assert made.on("PL1")
    made.flip("PB2")
    assert not made.on("PL1")


@pytest.mark.parametrize("coil", ['.spare("coil")', '.pin("A2", N)'], ids=["spare", "return only"])
def test_a_coil_that_the_drawing_does_not_feed_leaves_its_contacts_to_the_test(
    panel: Make, coil: str
) -> None:
    made = panel(
        LAMPS,
        f'CR1 = ControlRelay("CR1"){coil}',
        "with power(X, ret=N), wire(CR1): load(PL1)",
    )
    made.flip("CR1.contact")
    assert made.on("PL1")


# ── when a part is on ───────────────────────────────────────────────────

TB = 'TB = Strip("TB", S=Terminals(4, wires=5))'
MOTORS = 'MTR1, MTR2 = Motor("MTR1"), NineLeads("MTR2")'


@pytest.mark.parametrize(
    ("rows", "move", "before", "after"),
    [
        pytest.param(
            [
                "with power(L1, ret=TB[1]), wire(PB2.nc): load(H1)",
                "with power(L2, ret=TB[1]): load(H2)",
                "with power(L3, ret=TB[1]): load(H3)",
            ],
            "PB2",
            "H1 H2 H3",
            "H2 H3",
            id="three heaters in star, and one line lost",
        ),
        pytest.param(
            [
                "with power(L1, ret=TB[1]), wire(PB2.nc): load(H1)",
                "with power(TB[1], ret=L2): load(H2)",
            ],
            "PB2",
            "H1 H2",
            "",
            id="two heaters in series",
        ),
        pytest.param(
            [
                "with power(L1, ret=TB[1]): load(H1)",
                "with power(TB[1], ret=TB[2]): load(H2)",
                "with power(TB[2], ret=L2), wire(PB2.nc): load(H3)",
            ],
            "PB2",
            "H1 H2 H3",
            "",
            id="three heaters in series, with a contact between two of them",
        ),
        pytest.param(
            [
                "with power(L1, ret=TB[1]): load(H1)",
                "with power(L2, ret=TB[1]): load(H2)",
                "with power(TB[1], ret=TB[2]): load(H3)",
                "with power(TB[2], ret=L3), wire(PB1): load(H4)",
            ],
            "PB1",
            "H1 H2",
            "H1 H2 H3 H4",
            id="a heater with nothing behind it but itself",
        ),
        pytest.param(
            [
                "with power(L1, ret=TB[1]): load(H1)",
                "with power(TB[1], ret=TB[2]): load(H2)",
                "with power(TB[2], ret=L2): load(H3)",
                "with power(L3), wire(PB1): feed(TB[2])",
            ],
            "PB1",
            "",
            "H1 H2 H3",
            id="heaters in series past a place that a contact can feed",
        ),
        pytest.param(
            [
                "with power(X, ret=TB[1]): load(PL1)",
                "with power(N), wire(PB2.nc): feed(TB[1])",
            ],
            "PB2",
            "PL1",
            "",
            id="a lamp whose neutral opens",
        ),
        pytest.param(
            [
                "with power(X, ret=TB[1]): load(PL1)",
                "with power(TB[1], ret=N): load(CR1)",
                "with power(X), wire(PB1): feed(TB[1])",
            ],
            "PB1",
            "",
            "CR1",
            id="a lamp and a coil that meet where a contact can feed the coil",
        ),
        pytest.param(
            [
                "with power(L1, ret=TB[1]): load(H1)",
                "with power(L2, ret=TB[1]): load(H2)",
                "with power(A1, ret=TB[1]): load(H3)",
                "with power(L3), wire(PB1): feed(TB[1])",
            ],
            "PB1",
            "",
            "H1 H2",
            id="three heaters whose lines are not all of one supply",
        ),
        pytest.param(
            [
                "PS1, PS2, PS3 = [PowerSupply(f'PS{n}') for n in (1, 2, 3)]",
                "with power(PS1.pos, ret=TB[1]): load(PL1)",
                "with power(PS2.pos, ret=TB[1]): load(PL2)",
                "with power(PS3.pos, ret=TB[1]): load(PL3)",
                "with power(PS1.neg), wire(PB2.nc): feed(TB[1])",
            ],
            "PB2",
            "PL1 PL2 PL3",
            "",
            id="three lamps on three supplies whose return opens",
        ),
        pytest.param(
            [
                'MTR1.pin({"T1": L1, "T2": L2})',
                "with power(L3), wire(PB1): load(H1)",
            ],
            "PB1",
            "",
            "",
            id="a motor with a lead that nothing connects",
        ),
        pytest.param(
            [
                'MTR1.pin({"T1": L1, "T2": L2, "T3": TB[1]})',
                "with power(L3), wire(PB1): load(H1)",
            ],
            "PB1",
            "",
            "",
            id="a motor with a lead on a terminal that nothing feeds",
        ),
        pytest.param(
            [
                "with power(W1), wire(PB2.nc) as A: ...",
                "with power(A, W2, W3): load(MTR1)",
                "with power(A, ret=WN): load(PL1)",
            ],
            "PB2",
            "PL1 MTR1",
            "",
            id="a motor that loses a line, and a lamp on that line",
        ),
        pytest.param(
            [
                "with power(L1), wire(PB2.nc) as A: ...",
                'MTR2.pin({"T1": A, "T2": L2, "T3": L3, "T4": MTR2["T7"]})',
                'MTR2.pin({"T5": MTR2["T8"], "T6": MTR2["T9"]})',
            ],
            "PB2",
            "MTR2",
            "",
            id="a motor whose other leads are joined only to each other",
        ),
        pytest.param(
            ["with power(X, ret=X): load(PL1)", "with power(X, ret=N), wire(PB1): load(PL2)"],
            "PB1",
            "",
            "PL2",
            id="a lamp with both leads on one line",
        ),
    ],
)
def test_what_is_on(panel: Make, rows: list[str], move: str, before: str, after: str) -> None:
    allowed = ("same-supply", "not-fed")
    made = panel(BUTTONS, LAMPS, RELAYS, HEATERS, MOTORS, TB, *rows, allowed=allowed)
    assert made.lit() == before
    made.flip(move)
    assert made.lit() == after


@pytest.mark.parametrize(
    "lines",
    ["L1 L2 L3", "W1 W2 W3", "A1 A2 A3", "VFD1['U/T1'] VFD1['V/T2'] VFD1['W/T3']"],
    ids=["three lines", "with a neutral", "no voltage stated", "a drive with no voltage stated"],
)
def test_two_motors_in_star_and_in_delta(panel: Make, lines: str) -> None:
    """The windings of each motor are in star, also when a second motor has the same star point."""
    a, b, c = lines.split()
    made = panel(
        'CB1, MTR1, VFD1 = Breaker("CB1", poles=1), Wound("MTR1"), Vfd("VFD1")',
        'MTR2 = Wound("MTR2")',
        "with power(L1, L2, L3): load(VFD1)",
        *(f'K{n} = Contactor("K{n}").spare("coil")' for n in "MSD"),
        f"with power({a}), wire(CB1) as A: ...",
        f"with power(A, {b}, {c}), wire(KM) as (U, V, W): ...",
        f"with power({b}, {c}, A), wire(KD) as (R, S, T): ...",
        "with power(R, S, T): feed(KS.poles)",
        'KS.pin("2T1", KS["4T2"]).pin("4T2", KS["6T3"])',
        *(f'MTR{n}.pin({{"U1": U, "V1": V, "W1": W, "U2": R, "V2": S, "W2": T}})' for n in (1, 2)),
    )

    def on() -> list[bool]:
        return [made.on("MTR1"), made.on("MTR2")]

    made.flip("VFD1.output")
    seen = [on()]
    for move in ("KM.poles", "KS.poles", "KS.poles", "KD.poles", "CB1"):
        made.flip(move)
        seen.append(on())
    assert seen == [[each] * 2 for each in (False, False, True, False, True, False)]
    made.flip("KD.poles", "KS.poles")
    assert on() == [False, False]
    made.flip("CB1")
    assert on() == [True, True]


def test_heaters_on_a_star_contactor(panel: Make) -> None:
    """With a neutral in the supply, the place can be a neutral bar that has lost its feed."""

    def lit(lines: str) -> str:
        rows = [f"with power({x}, ret=TB[{n}]): load(H{n})" for n, x in enumerate(lines.split(), 1)]
        made = panel(
            HEATERS,
            BUTTONS,
            TB,
            'KS = Contactor("KS").spare("coil")',
            *rows,
            "with power(TB[1], TB[2], TB[3]): feed(KS.poles)",
            'KS.pin("2T1", KS["4T2"]).pin("4T2", KS["6T3"])',
            # A contact can feed the place, so only three lines make it a star.
            f"with power({lines.split()[0]}), wire(PB1): feed(TB[1])",
            allowed=("not-fed",),
        )
        assert made.lit() == ""
        made.flip("KS.poles")
        return made.lit()

    assert lit("L1 L2 L3") == "H1 H2 H3"
    assert lit("W1 W2 W3") == ""


def test_an_input_is_on_between_its_pin_and_its_common(panel: Make) -> None:
    made = panel(
        BUTTONS,
        'PLC1, SS1, RD1 = Plc("PLC1"), SoftStarter("SS1"), Reader("RD1")',
        "with power(P): load(PLC1)",
        "with power(M), wire(PB2.nc) as Z: ...",
        'PLC1.pin("C1", Z)',
        'RD1.pin("0V", Z)',
        "with power(P), wire(PB1) as A: sense(PLC1.x1)",
        "with power(A): sense(SS1.start)",
        "with power(A): sense(RD1)",
    )
    inputs = ("PLC1.x1", "RD1.x1", "SS1.start")
    seen = [[made.on(x) for x in inputs]]
    for move in ("PB1", "PB2"):
        made.flip(move)
        seen.append([made.on(x) for x in inputs])
    # The type of SS1 states no common, so a source at the pin is enough.
    assert seen == [[False] * 3, [True] * 3, [False, False, True]]


# ── the outputs of devices ──────────────────────────────────────────────


@pytest.mark.parametrize(
    ("supply", "lines", "plus", "minus"),
    [
        ('PowerSupply("S1", volts_out="24vdc", phases=3)', "L1, L2, L3", "pos", "neg"),
        ('Transformer("S1", primary="480vac", secondary="120vac")', "L1, L2", "x1", "x2"),
    ],
)
def test_the_outputs_of_a_supply_are_live_while_its_input_is_on(
    panel: Make, supply: str, lines: str, plus: str, minus: str
) -> None:
    made = panel(
        LAMPS,
        f'S1, CB1 = {supply}, Breaker("CB1", poles={lines.count("L")})',
        f"with power({lines}), wire(CB1): load(S1)",
        f"with power(S1.{plus}, ret=S1.{minus}): load(PL1)",
    )
    assert made.on("PL1")
    made.flip("CB1")
    assert not made.on("PL1")
    made.flip("CB1")
    assert made.on("PL1")


def test_a_supply_that_the_drawing_does_not_feed_is_live(panel: Make) -> None:
    made = panel(
        LAMPS,
        'PS1 = PowerSupply("PS1", volts_out="24vdc")',
        "with power(PS1.pos, ret=PS1.neg): load(PL1)",
    )
    assert made.on("PL1")


def test_a_supply_with_a_wrong_return_is_dead(panel: Make) -> None:
    made = panel(
        LAMPS,
        'PS1 = PowerSupply("PS1", volts_out="24vdc")',
        "with power(X, ret=WN): load(PS1)",
        "with power(PS1.pos, ret=PS1.neg): load(PL1)",
    )
    assert made.lit() == ""


def test_the_valve_follows_the_call_for_heat(panel: Make) -> None:
    made = panel(
        BUTTONS,
        'R3, SV1 = IgnitionControl("R3"), GasValve("SV1")',
        "with power(X, ret=N), wire(PB1): load(R3.call)",
        "with power(R3.valve, ret=N): load(SV1)",
    )
    assert not made.on("SV1")
    made.flip("PB1")
    assert made.on("SV1")
    made.flip("PB1")
    assert not made.on("SV1")


def test_power_passes_the_output_of_a_dead_supply(panel: Make) -> None:
    made = panel(
        BUTTONS,
        LAMPS,
        'PS1, CB1 = PowerSupply("PS1", volts_out="24vdc"), Breaker("CB1", poles=1)',
        "with power(X, ret=N), wire(CB1): load(PS1)",
        TB,
        "with power(PS1.pos): feed(TB[1])",
        "with power(P), wire(PB1): feed(TB[1])",
        "with power(TB[1], ret=M): load(PL1)",
        "with power(TB[1], ret=PS1.neg): load(PL2)",
    )
    assert made.lit() == "PL2"
    # Both lamps get the plus of P. PL2 has no way back, because the minus of PS1 is dead.
    made.flip("CB1", "PB1")
    assert made.lit() == "PL1"


# ── timers ──────────────────────────────────────────────────────────────


def test_an_on_delay_is_timing_until_the_test_waits(panel: Make) -> None:
    made = panel(
        BUTTONS,
        LAMPS,
        'TR1 = TimerRelay("TR1", on_delay="5 s", contacts="SPDT")',
        "with power(X, ret=N), wire(PB1): load(TR1)",
        "with power(X, ret=N), wire(TR1.timed.no): load(PL1)",
        "with power(X, ret=N), wire(TR1.contact.no): load(PL2)",
    )
    made.wait()
    assert made.lit() == ""
    made.flip("PB1")
    assert made.lit() == "PL2"
    made.wait()
    assert made.lit() == "PL1 PL2"
    made.flip("PB1")
    assert made.lit() == ""
    # A timer that loses its power before the time is up starts from zero.
    made.press("PB1")
    made.wait()
    assert made.lit() == ""


def test_an_off_delay_holds_until_the_test_waits(panel: Make) -> None:
    made = panel(
        BUTTONS,
        LAMPS,
        'C1 = Contactor("C1", aux="NO").mount(TimerBlock(off_delay="30 s"))',
        "with power(X, ret=N), wire(PB1): load(C1)",
        "with power(X, ret=N), wire(C1.timed): load(PL1)",
        "with power(X, ret=N), wire(C1.aux): load(PL2)",
    )
    made.flip("PB1")
    assert made.lit() == "PL1 PL2"
    made.flip("PB1")
    assert made.lit() == "PL1"
    made.flip("PB1")
    assert made.lit() == "PL1 PL2"
    made.flip("PB1")
    made.wait()
    assert made.lit() == ""


def test_a_timer_with_a_start_input(panel: Make) -> None:
    made = panel(
        BUTTONS,
        LAMPS,
        'TR1 = Started("TR1", on_delay="5 s")',
        "with power(X, ret=N): load(TR1)",
        "with power(X), wire(PB1): sense(TR1.start)",
        "with power(X, ret=N), wire(TR1.no): load(PL1)",
    )
    made.wait()
    assert not made.on("PL1")
    made.flip("PB1")
    made.wait()
    assert made.on("PL1")


@pytest.mark.parametrize("wired", [True, False], ids=["start wired", "start not wired"])
def test_a_timer_with_a_start_input_drops_when_it_loses_its_supply(
    panel: Make, wired: bool
) -> None:
    made = panel(
        BUTTONS,
        LAMPS,
        'TR1 = Started("TR1", off_delay="5 s")',
        "with power(X, ret=N), wire(PB2.nc): load(TR1)",
        *["with power(X), wire(PB1): sense(TR1.start)"] * wired,
        "with power(X, ret=N), wire(TR1.no): load(PL1)",
    )
    made.flip("PB1")
    assert made.on("PL1")
    made.flip("PB2")
    assert not made.on("PL1")
    made.flip("PB2")
    assert made.on("PL1")
    if wired:
        made.flip("PB1")
        assert made.on("PL1")
        made.wait()
        assert not made.on("PL1")


def test_waiting_goes_on_until_no_timer_is_left(panel: Make) -> None:
    made = panel(
        LAMPS,
        *(f'TR{n} = TimerRelay("TR{n}", on_delay="{n} s")' for n in (1, 2, 3)),
        "with power(X, ret=N): load(TR1)",
        "with power(X, ret=N), wire(TR1.no): load(TR2)",
        "with power(X, ret=N), wire(TR2.no): load(TR3)",
        "with power(X, ret=N), wire(TR3.no): load(PL1)",
    )
    assert not made.on("PL1")
    made.wait()
    assert made.on("PL1")


@pytest.mark.parametrize(
    ("proof", "alarm", "lit"),
    [("2 s", "10 s", ""), ("1 min", "10 s", "CR1"), ("200 ms", "0.5 s", "")],
)
def test_the_shorter_time_is_up_first(panel: Make, proof: str, alarm: str, lit: str) -> None:
    """TR1 proves that the fan runs. TR2 latches the alarm CR1 when the proof comes too late."""
    made = panel(
        BUTTONS,
        RELAYS,
        f'TR1, TR2 = TimerRelay("TR1", on_delay="{proof}"), TimerRelay("TR2", on_delay="{alarm}")',
        "with power(X, ret=N), wire(PB1) as A: load(TR1)",
        "with power(A, ret=N), wire(TR1.nc): load(TR2)",
        "with power(X, ret=N), wire(Or(TR2.no, CR1.contact[1])): load(CR1)",
    )
    made.flip("PB1")
    made.wait()
    assert made.lit() == lit


def test_a_timer_keeps_the_time_that_it_has_left(panel: Make) -> None:
    """TR1 is up after 5 s. TR3 would be up after 6 s, and TR1 stops it."""
    made = panel(
        BUTTONS,
        RELAYS,
        *(f'TR{n} = TimerRelay("TR{n}", on_delay="{s} s")' for n, s in ((1, 5), (2, 3), (3, 3))),
        "with power(X, ret=N), wire(PB1) as A: load(TR1)",
        "with power(A, ret=N): load(TR2)",
        "with power(A, ret=N), wire(TR2.no, TR1.nc): load(TR3)",
        "with power(X, ret=N), wire(Or(TR3.no, CR1.contact[1])): load(CR1)",
    )
    made.flip("PB1")
    made.wait()
    assert not made.on("CR1")


# ── drawings that never rest ────────────────────────────────────────────


def ring(first: int, count: int) -> list[str]:
    """Return *count* relays in a ring, where each one turns the next one off."""
    tags = [f"CR{first + n}" for n in range(count)]
    return [f'{x} = ControlRelay("{x}", contacts="NC")' for x in tags] + [
        f"with power(A, ret=N), wire({last}.nc): load({x})"
        for last, x in zip([tags[-1], *tags], tags, strict=False)
    ]


def test_relays_that_chase_each_other_are_an_error_with_their_names(panel: Make) -> None:
    made = panel(
        BUTTONS,
        LAMPS,
        "with power(X), wire(PB1) as A: ...",
        *ring(1, 3),
        "with power(A, ret=N): load(PL1)",
    )
    with pytest.raises(Unsettled, match="never rest: CR1, CR2, CR3$"):
        made.flip("PB1")


def test_the_error_names_a_relay_of_a_module_by_its_own_name(panel: Make) -> None:
    made = panel(
        "from ferrule.hardware.automationdirect import RS4N_DE",
        BUTTONS,
        "module = RS4N_DE('R1-4', relays='R1..R4').spare('coil[2..4]', 'ch[2..4]')",
        "R1, R2, R3, R4 = module.relays",
        'CR1 = ControlRelay("CR1", contacts="NC")',
        "with power(P), wire(PB1) as A: ...",
        "with power(A, ret=M), wire(CR1.nc): load(R1)",
        "with power(A, ret=M), wire(R1.ch): load(CR1)",
    )
    with pytest.raises(Unsettled, match="never rest: CR1, R1$"):
        made.flip("PB1")


def test_rings_that_take_very_long_to_repeat_are_an_error_too(panel: Make) -> None:
    # Together these rings come back to a state after 2 x 3 x 5 x 7 x 11 x 13 steps.
    rings = {1: 3, 4: 5, 9: 7, 16: 11, 27: 13}
    lines = [line for first, count in rings.items() for line in ring(first, count)]
    made = panel(BUTTONS, "with power(X), wire(PB1) as A: ...", *lines)
    names = ", ".join(f"CR{n}" for n in range(1, 40))
    with pytest.raises(Unsettled, match=f"never rest: {names}$"):
        made.flip("PB1")


def test_timers_that_start_each_other_forever_are_an_error(panel: Make) -> None:
    made = panel(
        BUTTONS,
        RELAYS,
        'TR1, TR2 = [TimerRelay(f"TR{n}", on_delay="1 s") for n in (1, 2)]',
        "with power(X, ret=N), wire(PB1, TR2.nc): load(TR1)",
        "with power(X, ret=N), wire(TR1.no): load(TR2)",
    )
    made.wait()
    made.flip("PB1")
    with pytest.raises(Unsettled, match="never rest: TR1, TR2$"):
        made.wait()


# ── whole panels ────────────────────────────────────────────────────────


def example(name: str) -> Panel:
    project = ferrule.record(ROOT / "examples" / name / f"{name}.py")
    return Panel(resolve(project, collect(project), read_lock(None)))


def test_the_pump() -> None:
    made = example("pump")
    assert not made.on("MTR1")
    made.flip("LS1", "LS2")
    assert [made.on(f"PLC1.x[{n}]") for n in (1, 2, 3)] == [True, True, False]
    made.flip("PLC1.y[1]")
    assert [made.on(x) for x in ("CR1", "M1", "MTR1", "PLC1.x[3]")] == [True] * 4
    made.flip("OL1.trip")
    assert [made.on(x) for x in ("CR1", "M1", "MTR1", "PLC1.x[3]")] == [True, False, False, False]
    made.flip("OL1.trip")
    made.flip("CB2")
    assert not any(made.on(x) for x in ("PS1", "PLC1", "CR1", "M1", "MTR1", "PLC1.x[1]"))
    made.flip("CB2")
    assert made.on("MTR1")
    made.flip("CB1")
    assert not made.on("MTR1")
    assert made.on("M1")


def test_the_tumbler() -> None:
    made = example("tumbler")

    def on(*names: str) -> str:
        return " ".join(name for name in names if made.on(name))

    loads = ("MTR1", "MTR2", "R4.coil", "R3.call", "SV1", "AS1", "HMI1")
    inputs = tuple(f"PLC1.x[{n}]" for n in range(1, 7))
    assert on(*loads, *inputs) == "HMI1"
    assert on("PWS1", "T1", "PLC1") == "PWS1 T1 PLC1"
    # The PLC runs both motors and calls for heat. Without air flow there is no heat.
    made.flip("PLC1.y[1]", "PLC1.y[2]", "PLC1.y[3]")
    assert on(*loads, *inputs) == "MTR1 MTR2 HMI1 PLC1.x[5] PLC1.x[6]"
    made.flip("LS3")
    assert on(*loads, *inputs) == "MTR1 MTR2 R4.coil R3.call SV1 HMI1 PLC1.x[3] PLC1.x[5] PLC1.x[6]"
    # A high limit stops the gas. The sail relay is ahead of it.
    made.flip("TS1")
    assert on("R4.coil", "R3.call", "SV1") == "R4.coil"
    made.flip("TS1")
    # The speed switch of the blower opens when the blower trips.
    made.flip("OL2.trip")
    assert on("MTR1", "MTR2", "R4.coil", "R3.call", "SV1") == "MTR1 R4.coil"
    made.flip("OL2.trip")
    made.flip("FU1", "LS1", "LS2")
    assert on(*inputs) == "PLC1.x[3] PLC1.x[5] PLC1.x[6]"
    made.flip("FU1")
    assert on(*inputs) == " ".join(x for x in inputs if x != "PLC1.x[4]")
    # CB1 feeds both control supplies, so everything stops.
    made.flip("CB1")
    assert on(*loads, *inputs, "PWS1", "T1", "PLC1") == ""


def test_the_order_of_the_file_changes_nothing(panel: Make) -> None:
    """The drawing has a supply, a safety relay, a star, and a timer with a start input."""
    devices = [
        'PS1, CB1 = PowerSupply("PS1", volts_out="24vdc"), Breaker("CB1", poles=1)',
        'ES1, SR1 = EStop("ES1", contacts="NC NC"), SafetyRelay("SR1")',
        'TR1, MTR1 = Started("TR1", on_delay="5 s"), Wound("MTR1")',
        *(f'K{n} = Contactor("K{n}")' for n in "MS"),
        'KD = Contactor("KD").spare("coil")',
        BUTTONS,
        LAMPS,
    ]
    rows = [
        "with power(X, ret=N), wire(CB1): load(PS1)",
        "with power(PS1.pos, ret=PS1.neg): load(SR1)",
        "with power(SR1.s11): sense(SR1.s52)",
        "with power(SR1.s11), wire(ES1.contact[1].nc): sense(SR1.s12)",
        "with power(SR1.s21), wire(ES1.contact[2].nc): sense(SR1.s22)",
        "with power(SR1.s11), wire(PB1): sense(SR1.reset)",
        "with power(X, ret=N): load(TR1)",
        "with power(X), wire(SR1.out1): sense(TR1.start)",
        "with power(X, ret=N), wire(SR1.out2): load(KM)",
        "with power(X, ret=N), wire(TR1.no): load(KS)",
        "with power(A1, A2, A3), wire(KM) as (U, V, W):\n"
        '        MTR1.pin({"U1": U, "V1": V, "W1": W})',
        "with power(A2, A3, A1), wire(KD) as (R, S, T):\n"
        '        MTR1.pin({"U2": R, "V2": S, "W2": T})\n'
        "        feed(KS.poles)",
        'KS.pin("2T1", KS["4T2"]).pin("4T2", KS["6T3"])',
        "with power(PS1.pos, ret=PS1.neg), wire(SR1.aux.nc): load(PL1)",
    ]
    pick = random.Random(0)
    for turn in range(8):
        if turn:
            pick.shuffle(devices)
            pick.shuffle(rows)
        made, seen = panel(*devices, *rows), []
        for move in ("rest", "PB1", "wait", "ES1", "ES1", "PB1", "wait", "CB1"):
            if move == "wait":
                made.wait()
            elif move == "PB1":
                made.press(move)
            elif move != "rest":
                made.flip(move)
            seen.append({x for x in ("SR1", "TR1.start", "KM", "KS", "MTR1", "PL1") if made.on(x)})
        assert seen == [
            {"SR1", "PL1"},
            {"SR1", "TR1.start", "KM"},
            {"SR1", "TR1.start", "KM", "KS", "MTR1"},
            {"SR1", "PL1"},
            {"SR1", "PL1"},
            {"SR1", "TR1.start", "KM"},
            {"SR1", "TR1.start", "KM", "KS", "MTR1"},
            set(),
        ]


# ── random drawings ─────────────────────────────────────────────────────


class Rungs:
    """A random relay ladder, and what a person who reads each rung by itself expects of it."""

    def __init__(self, seed: int) -> None:
        pick = random.Random(seed)
        self.buttons = ["PB1", "PB2", "PB3"]
        self.relays = [f"CR{n}" for n in range(1, 6)]
        self.delays = {f"TR{n}": (pick.choice(("on", "off")), pick.randint(1, 4)) for n in (1, 2)}
        self.devices = [f'{x} = Pushbutton("{x}", contacts="NO NC NO")' for x in self.buttons]
        self.devices += [f'{x} = ControlRelay("{x}", contacts="NO NC NO")' for x in self.relays]
        self.devices += [
            f'{x} = TimerRelay("{x}", {way}_delay="{time} s", timed="NO NC")'
            for x, (way, time) in self.delays.items()
        ]
        free = [(x, n, n == 2) for x in (*self.buttons, *self.relays) for n in (1, 2, 3)]
        free += [(x, n, n == 2) for x in self.delays for n in (1, 2)]
        pick.shuffle(free)
        self.rungs: dict[str, list[list[tuple[str, int, bool]]]] = {
            coil: [
                [free.pop() for _ in range(pick.randint(1, 2))]
                for _ in range(pick.choice((1, 1, 2)))
            ]
            for coil in (*self.relays, *self.delays)
        }
        self.rows = [
            f"with power(X, ret=N), wire({', '.join(map(self._text, rung))}): load({coil})"
            for coil, rung in self.rungs.items()
        ]
        self.state = dict.fromkeys((*self.buttons, *self.relays, *self.delays), False)
        self.coil = dict.fromkeys(self.delays, False)
        self.left: dict[str, int] = {}

    def _text(self, group: list[tuple[str, int, bool]]) -> str:
        family = {"T": "timed"}
        each = [f"{x}.{family.get(x[0], 'contact')}[{n}]{'.nc' * nc}" for x, n, nc in group]
        return f"Or({', '.join(each)})" if len(each) > 1 else each[0]

    def settle(self) -> bool:
        """Move the relays until they rest, and say whether they do."""
        for _ in range(3000):
            on = {
                coil: all(any(self.state[x] != nc for x, _, nc in group) for group in rung)
                for coil, rung in self.rungs.items()
            }
            before = dict(self.state), dict(self.coil)
            self.state |= {x: on[x] for x in self.relays}
            for x, (way, time) in self.delays.items():
                self.coil[x] = on[x]
                if on[x] == self.state[x]:
                    self.left.pop(x, None)
                elif on[x] != (way == "on"):
                    self.state[x] = on[x]
                    self.left.pop(x, None)
                else:
                    self.left.setdefault(x, time)
            if before == (self.state, self.coil):
                return True
        return False

    def wait(self) -> bool:
        for _ in range(200):
            if not self.left:
                return True
            first = min(self.left.values())
            self.left = {x: time - first for x, time in self.left.items()}
            for x in [x for x, time in self.left.items() if not time]:
                self.state[x] = not self.state[x]
                del self.left[x]
            if not self.settle():
                return False
        return False


def ends(move: Callable[[], None]) -> bool:
    try:
        move()
    except Unsettled:
        return False
    return True


@pytest.mark.parametrize("first", range(0, 60, 10))
def test_random_ladders_settle_as_a_person_reads_them(tmp_path: Path, first: int) -> None:
    for seed in range(first, first + 10):
        want = Rungs(seed)
        rests = want.settle()
        pick = random.Random(seed)
        models = [model_of(tmp_path, drawing(*want.devices, *want.rows))]
        for _ in range(2):
            lines = [*pick.sample(want.devices, len(want.devices)), *pick.sample(want.rows, 7)]
            models.append(model_of(tmp_path, drawing(*lines)))
        if not rests:
            for model in models:
                with pytest.raises(Unsettled):
                    Panel(model)
            continue
        panels = [Panel(model) for model in models]
        for _ in range(12):
            verb = pick.choice(("flip", "wait"))
            tags = pick.sample(want.buttons, pick.randint(1, 2))
            if verb == "wait":
                rests, moves = want.wait(), [made.wait for made in panels]
            else:
                want.state |= {x: not want.state[x] for x in tags}
                rests, moves = want.settle(), [partial(made.flip, *tags) for made in panels]
            assert [ends(move) for move in moves] == [rests] * 3, seed
            if not rests:
                break
            expected = {x: want.state[x] for x in want.relays} | want.coil
            for made in panels:
                assert {x: made.on(x) for x in expected} == expected, seed


# ── movers that may stand anywhere ──────────────────────────────────────

FAN = (
    'CB1, MTR1 = Breaker("CB1", poles=3), Motor("MTR1")',
    "CR1, CR2, CR3 = [ControlRelay(f'CR{n}', contacts='NO') for n in (1, 2, 3)]",
    "with power(L1, L2, L3), wire(CB1) as (A, B, C): ...",
    "with power(A), wire(CR1) as U: ...",
    "with power(B), wire(CR2) as V: ...",
)


@pytest.mark.parametrize(
    ("lines", "opened", "may"),
    [
        # Both contacts of the button count as closed.
        (
            (
                LAMPS,
                'PB1 = Pushbutton("PB1", contacts="NO NC")',
                "with power(X, ret=N), wire(PB1.contact[1]): load(PL1)",
                "with power(X, ret=N), wire(PB1.contact[2].nc): load(PL2)",
            ),
            {},
            "PL1 PL2",
        ),
        # PL1 has its plus on one supply and its minus on another one.
        (
            (
                LAMPS,
                "with power(P): load(PL1)",
                'PL1.pin("X2", N)',
                "with power(X, ret=N): load(PL2)",
            ),
            {},
            "PL1 PL2",
        ),
        # No source reaches the point between the two lamps.
        (
            (LAMPS, 'PL2.pin("X2", N)', 'PL1.pin("X2", PL2["X1"])', "with power(X): load(PL1)"),
            {},
            "PL1 PL2",
        ),
        # A motor runs on with two lines, and a phase monitor drops.
        ((*FAN, "with power(U, V, C): load(MTR1)"), {}, "MTR1"),
        ((*FAN, "with power(U, V, C): load(MTR1)"), {"CR1"}, "MTR1"),
        ((*FAN, "with power(U, V, C): load(MTR1)"), {"CR1", "CR2"}, ""),
        (
            (
                *FAN,
                'PM1 = MonitoringRelay("PM1")',
                "with power(U, V, C): load(PM1)",
            ),
            {"CR1"},
            "",
        ),
    ],
    ids=[
        "two contacts of one button",
        "two supplies",
        "two lamps in series",
        "three lines",
        "two lines",
        "one line",
        "a phase monitor",
    ],
)
def test_what_may_have_power_while_most_contacts_are_free(
    panel: Make, lines: tuple[str, ...], opened: set[str], may: str
) -> None:
    made = panel(*lines, allowed=("not-fed",))
    recs = made.devices.values()
    loads = [(x, name) for x in recs for name, part in x.parts.items() if isinstance(part, Load)]
    at = {mover_of(*made._part(tag)): OFF for tag in opened}
    on = made.engine.powered(loads, at)
    assert " ".join(x[0].tag for x in loads if x in on) == may
