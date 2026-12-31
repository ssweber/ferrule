"""Work out each motor's full-load current from the NEC tables, and the contactors and overloads on it.

A motor is a part that the device type's `hp=` describes as a size, such as
the windings of `Motor`:

- Its table current (FLC) comes from NEC Table 430.250 for a three-phase
  motor and Table 430.248 for a single-phase one, by its `hp=` and the
  column that its voltage falls in. The column of 460 V covers 440 V to
  480 V, as the table's heading says. The voltage is the one that the
  drawing, the type or the part class states. When none states one, it is the
  voltage across the motor.
- The symbol that the page draws for the part says how many phases the motor
  has (`PHASES`). The ring prints the same number. The build never works it out from
  the wiring, because a single-phase motor with two speeds has three leads
  too.
- Its nameplate current (FLA) is its draw in amps, such as `fla=`.
- A contactor switches the motor when its main poles carry the motor's
  current: a walk downstream from their load side reaches the motor, or the
  current returns through them (opened.py). An overload protects the motor
  when the poles that its `amps=` describes carry the current in the same
  way.
- Each pole of a contactor or an overload may feed one winding of a motor in
  delta. The pole then carries 1/√3 of the motor's current (`share()`).
- The star contactor of a motor joins the ends of its windings while the
  motor starts. It counts a third of the motor's current (`STAR`).

A motor that the tables don't cover gets the reason in place of a current.
Nothing here reports a finding. The checks in checks/motors.py read the
result.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from ferrule.circuit import PoleKey, poles_of
from ferrule.currents import STAR, WINDING, feeds_one_winding, joins_star
from ferrule.data import Source, motor_columns, motor_current, unread
from ferrule.model import Model
from ferrule.opened import carried_by
from ferrule.parts import Through
from ferrule.project import DeviceRec, name_order, py_name
from ferrule.quantities import HP, NUMBERS, AmpRange, Amps, Unusable, Value, Voltage
from ferrule.volts import voltages

TABLES = {3: "Table 430.250", 1: "Table 430.248"}
"""The NEC table that gives the full-load current of a motor of each number of phases."""

PHASES: Mapping[str, Literal[1, 3]] = MappingProxyType({"motor_1ph": 1, "motor_3ph": 3})
"""The number of phases that the symbol of a motor states. Any other symbol states none."""


@dataclass(frozen=True)
class MotorLoad:
    """A motor, its table and nameplate currents, and the contactors and overloads on it.

    `hp` is the value that states its size, or None. `volts` is the voltage
    that the drawing, the type or the part class states for the part. When none
    states one, `volts` is the voltage across the motor, or None. `phases`
    is 3 or 1, as the symbol that the part draws states it (`PHASES`), or None.

    `flc` is the full-load current of NEC Table 430.250 or 430.248, in amps,
    and `source` the table's page. `flc` is None when the motor states no
    `hp=`, and an `Unusable` with the reason when the tables don't cover it.
    `fla` is the nameplate current in amps, from its draw in amps, or None.

    `contactors` and `overloads` list the devices that switch the motor and
    that protect it, sorted by tag with the numbers in order: C2 before C10.
    """

    rec: DeviceRec
    part: str
    hp: Value | None
    volts: Voltage | None
    phases: Literal[1, 3] | None
    flc: float | Unusable | None
    source: Source | None
    fla: float | None
    contactors: tuple[DeviceRec, ...]
    overloads: tuple[DeviceRec, ...]

    @property
    def key(self) -> tuple[int, str]:
        """What tells the motor from every other: its device's id and its part."""
        return id(self.rec), self.part

    @property
    def text(self) -> str:
        """How a finding names the motor: its device's tag, such as "MTR1"."""
        return py_name(self.rec.tag)

    @property
    def horsepower(self) -> float | None:
        """The horsepower that `hp=` states, or None."""
        return (
            self.hp.quantity.hp
            if self.hp is not None and isinstance(self.hp.quantity, HP)
            else None
        )

    @property
    def phases_missing(self) -> bool:
        """Whether the build needs the phases of the motor for its table current, and nothing states them.

        It is False for a motor on DC, which has no phases.
        """
        dc = self.volts is not None and self.volts.dc
        return self.horsepower is not None and self.phases is None and not dc

    @property
    def current_keywords(self) -> str:
        """The keywords that state the nameplate current, such as "fla=", or "" when the type has none."""
        return " or ".join(
            f"{name}="
            for name, (kind, parts) in self.rec.takes.items()
            if kind == "draw" and self.part in parts and NUMBERS.get(name, (None,))[0] is Amps
        )


def motors(model: Model) -> list[MotorLoad]:
    """Return every motor of every device, in declaration order.

    The first call works them out and keeps them on the model.
    """
    if model.motors is None:
        model.motors = _motors(model)
    return model.motors


def setting(rec: DeviceRec) -> Value | None:
    """Return the value that states the currents that *rec* can be set to, such as an overload's `amps=`."""
    return next(
        (v for v in rec.values if v.kind == "setting" and isinstance(v.quantity, AmpRange)), None
    )


def _motors(model: Model) -> list[MotorLoad]:
    loads = {(id(load.rec), load.part): load for load in voltages(model).loads}
    switched: dict[tuple[int, str], list[DeviceRec]] = {}
    guarded: dict[tuple[int, str], list[DeviceRec]] = {}
    for rec in model.project.devices:
        if rec.contactor:
            for key in set().union(*motors_on(model, contactor_poles(model, rec))):
                switched.setdefault(key, []).append(rec)
        stated = setting(rec)
        if stated is not None:
            for key in set().union(*motors_on(model, poles_of(rec, stated.parts))):
                guarded.setdefault(key, []).append(rec)
    found: list[MotorLoad] = []
    for rec in model.project.devices:
        for part in rec.motors:
            load = loads.get((id(rec), part))
            across = None if load is None else load.across
            phases = PHASES.get(rec.symbol_of(part))
            size = next((v for v in rec.values if v.kind == "size" and v.parts == (part,)), None)
            volts = _stated_volts(rec, part)
            if volts is None and across is not None:
                volts = across.voltage
            flc, source = _full_load(size, volts, phases)
            draw = None if load is None else load.draw
            fla = draw.amps if isinstance(draw, Amps) else None
            key = (id(rec), part)
            found.append(
                MotorLoad(
                    rec,
                    part,
                    size,
                    volts,
                    phases,
                    flc,
                    source,
                    fla,
                    tuple(sorted(switched.get(key, []), key=lambda r: name_order(r.tag))),
                    tuple(sorted(guarded.get(key, []), key=lambda r: name_order(r.tag))),
                )
            )
    return found


def _stated_volts(rec: DeviceRec, part: str) -> Voltage | None:
    """Return the voltage that the drawing, the type or the part class states for *part* of *rec*."""
    return next(
        (
            v.quantity
            for v in rec.values
            if v.kind == "volts" and v.parts == (part,) and isinstance(v.quantity, Voltage)
        ),
        None,
    )


def motors_on(model: Model, poles: Collection[PoleKey]) -> list[set[tuple[int, str]]]:
    """Return the motors in each of the sums of loads that *poles* carry (`Carried.sums`).

    Each motor is written as its `MotorLoad.key`. The motors that the walk
    reaches are in the first set.
    """
    return [
        {(id(load.rec), load.part) for load in loads if load.part in load.rec.motors}
        for loads in carried_by(model, poles).sums
    ]


def share(model: Model, poles: Collection[PoleKey], motor: MotorLoad) -> float:
    """Return the share of the current of *motor* that *poles* are sized for: 1, `WINDING` or `STAR`.

    It is `WINDING` when each pole feeds one winding of a motor in delta. A
    contactor there switches that share of the motor's horsepower too,
    because the winding is on the full voltage. It is `STAR` for the star
    contactor of the motor.
    """
    if feeds_one_winding(model, poles, motor.rec, motor.part):
        return WINDING
    return STAR if joins_star(model, poles, motor.rec, motor.part) else 1


def contactor_poles(model: Model, rec: DeviceRec) -> list[PoleKey]:
    """Return the main poles of the contactor *rec*, and of each device that is named on it."""
    hosted = [r for r in model.project.devices if (r.named_on or r) is rec]
    return [pole for r in hosted for pole in poles_of(r, main_poles(r))]


def main_poles(rec: DeviceRec) -> list[str]:
    """Return the Through parts of *rec* that are not auxiliary contacts, such as a contactor's poles."""
    return [n for n, p in rec.parts.items() if isinstance(p, Through) and not p.contact]


def column(phases: Literal[1, 3], volts: Voltage) -> tuple[int, Source] | None:
    """Return the voltage column of the full-load current table that *volts* falls in, and its source.

    The whole of *volts* must fall in one column, so "208..230vac" falls in
    none. Return None when no column holds it. The tables are for AC motors,
    so "230vdc" and "230vac/dc" fall in none.
    """
    if volts.dc:
        return None
    for heading, low, high, source in motor_columns(phases):
        if low <= volts.low and volts.high <= high:
            return heading, source
    return None


def _full_load(
    size: Value | None, volts: Voltage | None, phases: Literal[1, 3] | None
) -> tuple[float | Unusable | None, Source | None]:
    """Return the full-load current that the NEC tables give a motor, and its source.

    The current is None when the motor states no size. It is an `Unusable`
    with the reason when the tables don't cover the motor, or when the
    build can't read them from `nec.toml`.
    """
    if size is None or not isinstance(size.quantity, HP):
        return None, None
    hp = size.quantity.hp
    if volts is None:
        return Unusable(
            "the build can't tell the motor's voltage, so it can't pick a column of the NEC table"
        ), None
    if volts.dc:
        return Unusable(
            f"the motor runs on {volts}, and the build reads the tables of AC motors only"
        ), None
    if phases is None:
        return Unusable("nothing states whether the motor has one phase or three"), None
    missing = unread("nec", "motor_columns") or unread("nec", "motor_current")
    if missing is not None:
        return Unusable(missing), None
    table = TABLES[phases]
    found = column(phases, volts)
    if found is None:
        return Unusable(f"NEC {table} has no column for {volts}"), None
    heading, _ = found
    row = motor_current(phases, hp, heading)
    if row is None:
        return Unusable(f"NEC {table} gives no current for {hp:g} hp at {heading} V"), None
    return row
