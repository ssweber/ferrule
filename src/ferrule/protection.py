"""Work out what protects each point, what each protective part carries, and the wire it allows.

A protective part is a Through part that its type marks with `protects=`,
such as the poles of a `Breaker` or the path of a `Fuse`:

- A pole's load side is the side where a row leaves the pole, as the
  capacity walk reads it (capacity.py). A pole that no row passes has no
  load side, so it protects nothing.
- The part protects the point on the load side of each pole, and each point
  that the walk reaches from there before it crosses another protective
  part. The walk follows wires, terminals, jumpers and the poles of Through
  parts, open or closed. It goes downstream only, and it never enters a
  point that a rail or a supply output is on. So a breaker that feeds a
  transformer's primary does not protect the wires of its secondary.
- currents.py works out what each pole carries, past any protective part
  further down.
- The rating is the part's stated rating in amps, from the keyword that the
  type maps to the part, such as `amps=`, or from the part's `rating=`.

The gauge of the wires on a point comes from the lock's `[gauges]` table,
which a person edits. The build writes no gauge.

Nothing here reports a finding. The checks in checks/protection.py read
the result.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from typing import assert_never

from ferrule.capacity import Current, LeftOut, in_order, left_out, reach
from ferrule.currents import Carries, pole_current
from ferrule.data import (
    Source,
    awg_order,
    minimum_size,
    protection_max,
    rows,
    standard_ratings,
)
from ferrule.ids import PinId
from ferrule.parts import Through
from ferrule.project import DeviceRec, py_name
from ferrule.quantities import Unusable, Value
from ferrule.resolve import Model
from ferrule.volts import normalize

FACTOR = 1.25
"""The protection of a circuit is rated at 1.25 times its continuous load or more."""


def thinnest() -> tuple[str, str, Source] | None:
    """Return the thinnest control wire in an enclosure, its section and its source, from NFPA 79 §12.6.

    The size is in AWG, such as "18". The build sizes no wire for
    protection below it, and a thinner gauge in the lock is a warning.
    Wiring of electronic I/O may be thinner (`thinnest_electronic()`), but
    the build can't tell an electronic I/O circuit from a control circuit.
    Return None when the build can't read the row in `nfpa79.toml`.
    """
    return minimum_size("control", "enclosure")


def thinnest_electronic() -> tuple[str, str, Source] | None:
    """Return the thinnest wire of electronic I/O in an enclosure, its section and its source.

    Return None when the build can't read the row in `nfpa79.toml`.
    """
    return minimum_size("electronic", "enclosure")


@dataclass(frozen=True)
class Protection:
    """A protective part of a device, its rating, what each pole carries, and what it protects.

    `rating` is the value that states the rating, or None when nothing
    states one. `amps` is the rating in amps. It is None when nothing
    states a rating, and an `Unusable` with the reason when the rating
    can't be given in amps. `poles` has the current through each pole, in
    the order that the type lists them. Its `part` is the pin on the pole's
    load side, or the pole's second pin when no row passes the pole.
    `carries` has what currents.py gives for each of those poles, and `amps`
    of a pole is the most that it may carry. `points` holds the index of
    each point that the part protects.
    """

    rec: DeviceRec
    part: str
    rating: Value | None
    amps: float | Unusable | None
    poles: tuple[Current, ...]
    carries: tuple[Carries, ...]
    points: frozenset[int]

    @property
    def text(self) -> str:
        """How a finding names the part: its device's tag, such as "FU1"."""
        return py_name(self.rec.tag)

    @property
    def most(self) -> float:
        """The current of the pole that carries the most, in amps, or 0 when no pole carries one."""
        return max((pole.amps for pole in self.poles), default=0.0)

    @property
    def minimum(self) -> float | None:
        """The smallest rating that covers 1.25 times the load, or None when no pole counts a load."""
        return FACTOR * self.most if self.most > 0 else None


def protections(model: Model) -> list[Protection]:
    """Return every protective part of every device, in declaration order.

    The first call works them out and keeps them on the model.
    """
    if model.protections is None:
        model.protections = _protections(model)
    return model.protections


def _protections(model: Model) -> list[Protection]:
    col = model.collected
    downstream = reach(model)
    after = downstream.flow.after
    # Each protective pole, its device and part, and the pair of points that it crosses,
    # from its line side to its load side. A pole that no row passes has no pair.
    poles: list[tuple[DeviceRec, str, str, tuple[int, int] | None]] = []
    for rec in model.project.devices:
        for name, part in rec.parts.items():
            if not (isinstance(part, Through) and part.protects):
                continue
            for x, y in part.poles:
                a = model.point_of.get(col.pin(rec, x.name))
                b = model.point_of.get(col.pin(rec, y.name))
                if a is not None and b is not None and b in after.get(a, ()):
                    poles.append((rec, name, y.name, (a, b)))
                elif a is not None and b is not None and a in after.get(b, ()):
                    poles.append((rec, name, x.name, (b, a)))
                else:
                    poles.append((rec, name, y.name, None))
    crossings = {pair for *_, pair in poles if pair is not None}
    found: list[Protection] = []
    for rec in model.project.devices:
        for name, part in rec.parts.items():
            if not (isinstance(part, Through) and part.protects):
                continue
            currents: list[Current] = []
            each: list[Carries] = []
            points: set[int] = set()
            own = [p for p in poles if p[0] is rec and p[1] == name]
            for number, (_, _, pin, pair) in enumerate(own):
                start = set() if pair is None else {pair[1]}
                carries = pole_current(model, (rec, name, number))
                _, unseen = downstream.fed(downstream.walk(start))
                current = _current(pin, carries, unseen)
                if pair is None and not carries.loads:
                    left = (*current.left, LeftOut(rec, name, "not passed", "no row passes it"))
                    current = Current(pin, current.amps, current.counted, left)
                each.append(carries)
                currents.append(current)
                points |= downstream.walk(start, crossings)
            rating = rating_of(rec, name)
            amps = None if rating is None else normalize(rating.quantity, "A", None)
            found.append(
                Protection(rec, name, rating, amps, tuple(currents), tuple(each), frozenset(points))
            )
    return found


def _current(pin: str, carries: Carries, unseen: Iterable[LeftOut]) -> Current:
    """Return what the pole with *pin* on its load side carries, with the loads that it leaves out.

    *unseen* holds what the walk from there reaches and counts no draw for.
    """
    counted = carries.most.loads
    left = [left_out(x, "not added", "the build finds no supply across it") for x in carries.idle]
    for load in carries.loads:
        if any(load is x for x in counted):
            continue
        match load.amps:
            case None:
                left.append(left_out(load, "no draw"))
            case Unusable(reason=reason):
                left.append(left_out(load, "unusable draw", reason))
            case int() | float():
                why = "the build can't tell how much of its current adds to this sum"
                left.append(left_out(load, "not added", why))
            case other:
                assert_never(other)
    # A part with no pin to count its draw through is in no sum.
    left += in_order(x for x in unseen if x.why == "not told")
    return Current(pin, carries.most.amps, counted, tuple(left))


def rating_of(rec: DeviceRec, part: str) -> Value | None:
    """Return the value that states the rating of *part* of *rec*, or None.

    A rating of the part alone replaces one that it shares with other parts.
    """
    ratings = [v for v in rec.values if v.kind == "rating" and part in v.parts]
    return next((v for v in ratings if v.parts == (part,)), next(iter(ratings), None))


def standard_rating(minimum: float, fuse: bool) -> float | None:
    """Return the smallest standard rating at or above *minimum*, from NEC Table 240.6(A).

    A breaker has no fuse-only rating, so *fuse* is False for a breaker.
    Return None when *minimum* is above every rating in the table, or when
    the build can't read the table.
    """
    for amps, fuse_only, _ in standard_ratings():
        if (fuse or not fuse_only) and (amps > minimum or math.isclose(amps, minimum)):
            return amps
    return None


def covered_sizes() -> tuple[str, ...]:
    """Return each size that NEC 240.4(D) limits the protection of, from the thinnest wire up.

    The sizes are in AWG, from "18" to "10". They come from the copper rows
    of 240.4(D) alone, so the check of a gauge against its protection needs
    no ampacity table. Return no sizes when the build can't read 240.4(D).
    """
    found = {row["awg"] for row in rows("nec", "conductor_protection") if row["metal"] == "copper"}
    return tuple(sorted(found, key=awg_order, reverse=True))


def needed_gauge(amps: float) -> str | Unusable:
    """Return the thinnest copper wire, from 18 AWG up, that NEC 240.4(D) allows under *amps*.

    The size is in AWG, such as "16". NEC 240.4(D) covers 18 AWG to 10 AWG,
    so a rating above its largest limit gives an `Unusable`. So does a
    problem in the data files that hides 240.4(D) or the thinnest wire of
    NFPA 79 12.6.3 from the build.
    """
    floor, sizes = thinnest(), covered_sizes()
    if floor is None or not sizes:
        return Unusable("the build can't read NEC 240.4(D) or NFPA 79 12.6.3 from the data files")
    largest = 0.0
    for size in sizes:
        row = protection_max(size)
        if awg_order(size) > awg_order(floor[0]) or row is None:
            continue
        if row[0] > amps or math.isclose(row[0], amps):
            return size
        largest = max(largest, row[0])
    return Unusable(f"NEC 240.4(D) sizes copper wire for protection up to {largest:g} A only")


def point_gauges(model: Model) -> tuple[dict[int, list[tuple[PinId, str]]], list[PinId]]:
    """Return the gauges that the lock sets on each point, and the pins of the entries that set none.

    The first map is keyed by a point's index, and lists each entry on the
    point as its pin and its size in AWG, in the lock's order. The list
    holds the pin of each entry that names no pin of the drawing, and of
    each entry whose pin is on no point.
    """
    lock = model.lock
    on: dict[int, list[tuple[PinId, str]]] = {}
    stale: list[PinId] = []
    for key in sorted(lock.gauges, key=lambda k: lock.line(k, "gauges")):
        node = model.printed.get(key)
        point = None if node is None else model.point_of.get(node)
        if point is None:
            stale.append(key)
        else:
            on.setdefault(point, []).append((key, lock.gauges[key]))
    return on, stale


def rating_amps(protection: Protection) -> float | None:
    """Return the rating of *protection* in amps, or None when the build has no rating to use."""
    match protection.amps:
        case int() | float() as amps:
            return amps
        case Unusable() | None:
            return None
        case other:
            assert_never(other)
