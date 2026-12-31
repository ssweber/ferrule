"""Work out the current through each part that states a rating in amps and that no other module checks.

There are two kinds of rated part:

- A Source part, such as the output of a drive. The rating is the current
  that each of its lines may carry. A line is one pin, or the pins that the
  device joins inside.
- A Through part, such as the poles of a soft starter or the contact of a
  solid-state relay. The rating is the current that each pole may carry.

currents.py works out the two currents of each line and each pole.

Other modules check the ratings of a supply output pair (totals.py), of a
fuse or a breaker (protection.py), of a group with `per_point=`
(capacity.py) and of a contactor in horsepower (motors.py). A range that an
overload can be set to is no rating.

Two poles of one part between the same two points share the current, so
the build checks neither. It checks no output pin that shares a point with
another output pin or with a rail either.

Nothing here reports a finding. The check in checks/rated.py reads the result.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ferrule.circuit import poles_of
from ferrule.currents import Carries, Doubt, line_currents, pole_current
from ferrule.model import Model
from ferrule.opened import by_name
from ferrule.parts import Source as Output
from ferrule.parts import Through, is_output_pair
from ferrule.phasors import Sum, largest
from ferrule.project import DeviceRec
from ferrule.protection import rating_of
from ferrule.quantities import HP, VA, Unusable, Value
from ferrule.volts import LoadVolts, normalize, voltages


@dataclass(frozen=True)
class Rated:
    """The parts of a device that share one rating, and the largest currents of their lines or poles.

    `amps` is the rating in amps, or an `Unusable` with the reason.
    currents.py describes `sure`, `most`, `doubt` and `doubtful`, and
    `carries` holds them for each line or pole. `one_line` is True when the
    rating is in VA, and nothing shows that the three pins of the output are
    three lines. No current is sure then, and `doubt` is "pins". `unstated`
    lists the motors that the parts may carry and that state no current.
    """

    rec: DeviceRec
    parts: tuple[str, ...]
    rating: Value
    amps: float | Unusable
    carries: tuple[Carries, ...]
    one_line: bool
    unstated: tuple[LoadVolts, ...]

    @property
    def most(self) -> Sum:
        return largest(x.most for x in self.carries)

    @property
    def sure(self) -> Sum:
        return Sum() if self.one_line else largest(x.sure for x in self.carries)

    @property
    def doubt(self) -> Doubt | Literal["pins"]:
        doubt = self._top.doubt
        clear = doubt in ("no supply", "other supply")
        return "pins" if self.one_line and not clear else doubt

    @property
    def doubtful(self) -> tuple[LoadVolts, ...]:
        return self._top.doubtful

    @property
    def _top(self) -> Carries:
        most = self.most
        return next((x for x in self.carries if x.most is most), Carries())

    @property
    def supplies(self) -> bool:
        """Whether the parts are outputs, and not sets of poles."""
        return isinstance(self.rec.parts[self.parts[0]], Output)


def rated(model: Model) -> list[Rated]:
    """Return the parts that the module docstring describes, one entry for each rating."""
    found: list[Rated] = []
    for rec in model.project.devices:
        shared: dict[int, tuple[Value, list[str]]] = {}
        for name, part in rec.parts.items():
            rating = rating_of(rec, name)
            if rating is None or _checked(rec, name, rating):
                continue
            if isinstance(part, Output | Through):
                shared.setdefault(id(rating), (rating, []))[1].append(name)
        found += [_worked(model, rec, tuple(names), rating) for rating, names in shared.values()]
    return found


def _checked(rec: DeviceRec, name: str, rating: Value) -> bool:
    """Say whether another module checks *rating*, the rating of part *name*, or no module can."""
    part = rec.parts[name]
    return (
        is_output_pair(rec.parts, rating.parts)
        or (isinstance(part, Through) and part.protects is not None)
        or any(g.output and g.per_point and name in g.parts for g in rec.groups.values())
        # Horsepower is a rating of a contactor's poles, and no current.
        or isinstance(rating.quantity, HP)
    )


def _worked(model: Model, rec: DeviceRec, names: tuple[str, ...], rating: Value) -> Rated:
    """Return the currents of the parts *names* of *rec*, which share *rating*."""
    each = [pole_current(model, pole) for pole in poles_of(rec, names, nc=True)]
    for name in names:
        if isinstance(rec.parts[name], Output):
            each += line_currents(model, rec, name)
    each = [x for x in each if not x.shared]
    lines, shown = voltages(model).lines, voltages(model).three_phase
    output = next((k for k, x in lines.items() if x.rec is rec and (x.part,) == names), None)
    volts = None if output is None else lines[output].voltage
    amps = normalize(rating.quantity, "A", volts, three_phase=output in shown)
    one = output is not None and output not in shown and isinstance(rating.quantity, VA)
    unstated = by_name(x for c in each for x in c.loads if x.amps is None and _is_motor(x))
    return Rated(rec, names, rating, amps, tuple(each), one, unstated)


def _is_motor(load: LoadVolts) -> bool:
    return load.bus is None and load.part in load.rec.motors
