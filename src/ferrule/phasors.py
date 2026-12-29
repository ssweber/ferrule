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

`most()` adds phasors when it knows the direction of every current, all in
one supply. It then takes one power factor for all loads, because no
drawing states one. Otherwise it adds the amps, and that sum is never too
low.
"""

from __future__ import annotations

import cmath
import math
from collections.abc import Hashable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from itertools import combinations, pairwise
from typing import Literal

from ferrule.declare import Rail
from ferrule.model import Model
from ferrule.project import DeviceRec, name_order
from ferrule.volts import LoadVolts, voltages

Places = dict[Hashable, complex]
"""The potential of one source in each supply that it belongs to. A neutral is at 0."""


Way = tuple[complex, Hashable]
"""The direction of a current, with length 1, and the supply that it is in."""


@dataclass(frozen=True)
class Share:
    """The current of one load in a line or a pole.

    `ways` holds each direction that contacts can give the current. It is
    empty when the build can't tell one of them.
    """

    load: LoadVolts
    amps: float
    ways: frozenset[Way] = frozenset()


Angles = Literal["same", "known", "unknown"]


@dataclass(frozen=True)
class Sum:
    """A current in amps, and the loads that it adds up.

    `angles` is "same" when the currents are in phase, "known" when they are
    not, and "unknown" when the build can't tell. `amps` is then a plain sum.
    """

    amps: float = 0.0
    loads: tuple[LoadVolts, ...] = ()
    angles: Angles = "same"


def most(shares: Sequence[Share]) -> Sum:
    """Return the largest current that *shares* give when each load may be off, or on in any of its ways.

    Take a direction. Each load adds the part of its current that is in that
    direction, in the way that adds the most, or nothing. The largest sum
    over all directions is the current. A load whose direction the build
    can't tell adds all of its amps. So do two supplies, each with its own
    sum.
    """
    lost = [x for x in shares if len({supply for _, supply in x.ways}) != 1]
    supplies: dict[Hashable, list[Share]] = {}
    for x in shares:
        if all(x is not y for y in lost):
            supplies.setdefault(next(iter(x.ways))[1], []).append(x)
    found = [_most(supplies[key]) for key in sorted(supplies, key=str)]
    found += [plain(lost)] if lost else []
    loads = [x for each in found for x in each.loads]
    angles = found[0].angles if len(found) == 1 else "unknown"
    if lost and len(loads) > 1:
        angles = "unknown"
    return _sum(math.fsum(x.amps for x in found), loads, angles)


def _most(shares: Sequence[Share]) -> Sum:
    """Return the largest current of *shares*, which all have ways in one supply."""
    groups: dict[frozenset[float], list[Share]] = {}
    for x in shares:
        groups.setdefault(frozenset(angle(at) for at, _ in x.ways), []).append(x)
    ways = sorted({way for each in groups for way in each})
    # The loads that add something, and their ways, are the same between two of these angles.
    turns = {way + turn for way in ways for turn in (-math.pi / 2, math.pi / 2)}
    turns |= {(a + b) / 2 + turn for a, b in combinations(ways, 2) for turn in (0, math.pi)}
    edges = sorted({round(x % math.tau, 9) for x in turns})
    sums = []
    for low, high in pairwise([*edges, edges[0] + math.tau]):
        middle = (low + high) / 2
        # The first of two ways that are as good is the smaller one.
        best = {each: max(sorted(each), key=lambda x: math.cos(middle - x)) for each in groups}
        on = {each: way for each, way in best.items() if math.cos(middle - way) > 1e-6}
        added = [(x, way) for each, way in on.items() for x in groups[each]]
        if len({*on.values()}) > 1:
            amps = abs(sum(cmath.rect(x.amps, way) for x, way in added))
            sums.append(_sum(amps, [x.load for x, _ in added], "known"))
        else:
            sums.append(plain([x for x, _ in added]))
    return largest(sums)


def angle(way: complex) -> float:
    """Return the angle of *way* in radians, rounded, from 0 up to a full turn."""
    return round(cmath.phase(way) % math.tau, 9) % round(math.tau, 9)


def plain(shares: Sequence[Share]) -> Sum:
    """Return the sum of the amps of *shares*, as if they were in phase."""
    return _sum(math.fsum(x.amps for x in shares), [x.load for x in shares], "same")


def _sum(amps: float, loads: Iterable[LoadVolts], angles: Angles) -> Sum:
    """Return the sum of *loads*, in the order of their names, with *amps* rounded to a microampere.

    So two sums that are equal by hand are equal here.
    """
    return Sum(round(amps, 6), tuple(sorted(loads, key=lambda x: name_order(x.text))), angles)


def rank(total: Sum) -> tuple[float, list[tuple[list[int | str], str]]]:
    """Return the key that sorts sums from the largest to the smallest.

    The names of the loads decide between two equal sums, so that the order
    of the file does not.
    """
    return -total.amps, [name_order(load.text) for load in total.loads]


def largest(sums: Iterable[Sum]) -> Sum:
    """Return the largest of *sums*, or no current when there are none."""
    return min(sums, key=rank, default=Sum())


def direction(source: Places, others: Sequence[Places]) -> Way | None:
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
    named = {n: x.rail for n, x in enumerate(col.nodes) if x.rail is not None}
    rails = {n: rail for n, rail in named.items() if rail.supply_names}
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
