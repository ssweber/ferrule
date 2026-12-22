"""Add up currents that are not in phase.

A load draws its current from one source and returns it to the others. So
the current has a direction, which points from the middle of the load's
sources to the source that it flows from. `potentials()` places the sources
of these supplies as phasors:

- The three lines of an AC `Rail.supply()` that states its voltage are 120°
  apart, around the neutral. So are the three pins of one Source part, such
  as a drive's output, when `Voltages.three_phase` lists it.
- Two lines are 180° apart, with the neutral in the middle. When the supply
  states the voltages of a wye, they are 120° apart.
- Two supply outputs with a stated voltage are 180° apart. A center tap is
  in the middle of them when the drawing states the voltage of each pair.

The build knows no angle in any other supply, such as a wye transformer that
is written as four outputs.

`total()` adds phasors when it knows the direction of every current, all in
one supply. It then takes one power factor for all loads, because no
drawing states one. Otherwise it adds the amps, and that sum is never too
low.
"""

from __future__ import annotations

import cmath
import math
from collections.abc import Hashable, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from ferrule.declare import Rail
from ferrule.project import DeviceRec, name_order
from ferrule.resolve import Model
from ferrule.volts import LoadVolts, voltages

Places = dict[Hashable, complex]
"""The potential of one source in each supply that it belongs to. A neutral is at 0."""


@dataclass(frozen=True)
class Share:
    """The current of one load in a line or a pole.

    `phasor` is the direction of the current in `supply`, with length 1. It
    is None when the build can't tell the direction.
    """

    load: LoadVolts
    amps: float
    phasor: complex | None = None
    supply: Hashable = None


@dataclass(frozen=True)
class Sum:
    """A current in amps, and the loads that it adds up.

    `angles` is "same" when the currents are in phase, "known" when they are
    not, and "unknown" when the build can't tell. `amps` is then a plain sum.
    """

    amps: float = 0.0
    loads: tuple[LoadVolts, ...] = ()
    angles: Literal["same", "known", "unknown"] = "same"


def total(shares: Sequence[Share]) -> Sum:
    """Return the sum of *shares*, as phasors when the build knows every direction."""
    found = plain(shares)
    if len(shares) < 2:
        return found
    known = [x.phasor for x in shares if x.phasor is not None]
    if len(known) < len(shares) or len({x.supply for x in shares}) > 1:
        return replace(found, angles="unknown")
    if all(cmath.isclose(x, known[0], abs_tol=1e-9) for x in known):
        return found
    amps = abs(sum(x.amps * at for x, at in zip(shares, known, strict=True)))
    return replace(found, amps=amps, angles="known")


def plain(shares: Sequence[Share]) -> Sum:
    """Return the sum of the amps of *shares*, as if they were in phase."""
    loads = sorted((x.load for x in shares), key=lambda x: name_order(x.text))
    return Sum(math.fsum(x.amps for x in shares), tuple(loads))


def largest(sums: Iterable[Sum]) -> Sum:
    """Return the largest of *sums*, or no current when there are none.

    The names of the loads decide between two equal sums, so that the order
    of the file does not.
    """
    return min(
        sums,
        key=lambda x: (-round(x.amps, 9), [name_order(load.text) for load in x.loads]),
        default=Sum(),
    )


def direction(source: Places, others: Sequence[Places]) -> tuple[complex, Hashable] | None:
    """Return the direction of a current that flows from *source*, and its supply.

    *others* are the other sources of the load. The result is None when no
    supply places them all. It is None too for a load on three sources whose
    middle is not the neutral, such as two lines of a wye and the neutral.
    """
    every = [source, *others]
    shared = set.intersection(*(set(x) for x in every))
    if not shared:
        return None
    supply = min(shared, key=str)
    middle = sum(x[supply] for x in every) / len(every)
    away = source[supply] - middle
    if abs(away) < 1e-6 or len(every) > 2 and abs(middle) > 1e-6:
        return None
    return away / abs(away), supply


def potentials(model: Model) -> dict[int, Places]:
    """Return the places of each rail and each supply output that the build can place, by its node."""
    col = model.collected
    found: dict[int, Places] = {}
    rails = {n: x.rail for n, x in enumerate(col.nodes) if x.rail and x.rail.supply_names}
    neutrals = {rail.supply_names for rail in rails.values() if rail.neutral}
    for node, rail in rails.items():
        at = _rail(rail, rail.supply_names in neutrals)
        if at is not None:
            found[node] = {rail.supply_names: at}
    worked = voltages(model)
    outputs = [(key, worked.lines[key]) for key in worked.three_phase]
    places: list[tuple[Hashable, DeviceRec, str, list[complex]]] = [
        (key, x.rec, x.part, [_turned(120 * i) for i in range(3)]) for key, x in outputs
    ]
    # The voltages between the outputs of each device, by the names of the two parts.
    devices: dict[int, tuple[DeviceRec, dict[frozenset[str], float]]] = {}
    for (index, _), pair in worked.pairs.items():
        devices.setdefault(index, (pair.rec, {}))[1][frozenset(pair.parts)] = pair.voltage.high
    for index, (rec, volts) in devices.items():
        for names, straight in _straight(volts):
            places += [
                ((index, names), rec, x, [at] * len(rec.parts[x].pins)) for x, at in straight
            ]
    for supply, rec, name, each in places:
        for pin, at in zip(rec.parts[name].pin_names, each, strict=True):
            node = col.pin(rec, pin)
            found.setdefault(model.joined.get(node, node), {})[supply] = at
    return found


def _turned(degrees: float) -> complex:
    return cmath.rect(1, math.radians(degrees))


def _rail(rail: Rail, neutral: bool) -> complex | None:
    """Return the place of *rail*, or None. *neutral* says whether its supply has a neutral."""
    if rail.neutral:
        return 0
    lines, volts = len(rail.supply_names) - neutral, rail.voltage
    turn = 180
    if lines == 3 and volts is not None and volts.ac:
        turn = 120
    elif lines == 2 and neutral and volts is not None and rail.to_neutral is not None:
        # Split phase has twice the voltage to neutral between its lines, and a wye has √3 times.
        turn = 180 if volts.low > 1.9 * rail.to_neutral.low else 120
    elif lines > 2 or lines == 2 and neutral:
        return None
    return _turned(turn * rail.supply_names.index(rail.name))


def _straight(
    volts: dict[frozenset[str], float],
) -> Iterator[tuple[tuple[str, ...], list[tuple[str, complex]]]]:
    """Yield the names and the places of the outputs that are on one straight line.

    *volts* holds the voltage between two outputs of one device. They are the
    two ends of a winding, or two ends and a tap whose voltages add up.
    """
    groups: list[frozenset[str]] = []
    for two in volts:
        met = [group for group in groups if group & two]
        groups = [group for group in groups if not group & two] + [two.union(*met)]
    for group in groups:
        between = sorted((v, sorted(two)) for two, v in volts.items() if two <= group)
        high, (a, b) = between[-1]
        if len(group) == 2:
            yield (a, b), [(a, 1), (b, -1)]
        elif len(group) == len(between) == 3:
            (tap,) = group - {a, b}
            to_a, to_b = volts[frozenset((a, tap))], volts[frozenset((b, tap))]
            if math.isclose(to_a + to_b, high, rel_tol=0.01):
                yield (a, b, tap), [(a, to_a), (b, -to_b), (tap, 0)]
