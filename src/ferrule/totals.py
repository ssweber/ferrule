"""Work out the total load on each supply output pair, such as PWS1's + and - or T1's X1 and X2.

A supply output pair is the two parts of a device that its stated voltage
is between (`volts.supply_pairs()`). A load counts on a pair when the voltage
across the load comes from that pair alone (`Across.pairs`). The total
is the largest one that one position of the contacts gives, because ferrule
knows no duty cycle (`currents.most_at_once()`). A total uses the
voltage that the supply states, so a swing of the supply changes no total.
An output with three lines, such as a drive's, is no pair. rated.py works
out the current of each of its lines.

- On DC, the total is in amps.
- On AC, the total is in volt-amps.

`volts.normalize()` turns each draw and each rating into that unit, or
gives the reason it can't. Each load that a pair gives its voltage to is
either counted or listed as not counted, with the reason. A load with no
draw is listed. A load that two sources feed at once, or whose voltage the
build can't tell, is listed on each pair that feeds one of its points.

A draw that a device takes through its host's bus (`Bus`) has the voltage
across the host's part, so it counts on the pair that the host's part
counts on. A host's part that only rails feed counts on no pair, and
neither does the draw. When the build can't tell the voltage across the
host's part, the draw is listed on each pair that feeds a point of that
part. When no pair feeds one, or the declaration names no host that fits,
the draw is listed on every pair.

A coil on AC takes many times its sealed VA until its armature has closed.
So the total of a transformer's output has two figures for that moment too
(`Inrush`). They are plain sums, as in Hammond's way to size a transformer
("HPS Imperator Control Transformer Selection", step 4, method B, page
tTXF-2 of the PDF that `PH50MLI` cites in ferrule.hardware.automationdirect).

Nothing here reports a finding. The checks read the result: capacity.py,
unrated.py and inrush.py in checks/.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal, assert_never

from ferrule.capacity import LeftOut, Why, in_order, left_out, load_text
from ferrule.currents import most_at_once
from ferrule.model import Model
from ferrule.parts import Transform
from ferrule.project import name_order
from ferrule.quantities import VA, Unusable, Value
from ferrule.volts import LoadVolts, Pair, normalize, pins_of, voltages


@dataclass(frozen=True)
class Inrush:
    """What the coils on a transformer's output pair take for a moment, in VA.

    In `one`, a single coil closes and counts with its inrush. Every other
    load counts as it does in the total, so another coil counts with its
    sealed VA. `closing` is the coil that makes this figure largest. In
    `every`, each coil counts with its inrush. `coils` is how many state one.

    No contact is read. So the figures can be too high by the draw of loads
    that are never on together, such as the two coils of a reversing pair.
    They are too low only by what the note names: a load that is not counted,
    or a coil that states no inrush.

    `limit` is the pair's `inrush_va=`, or None when nothing states one.
    """

    closing: LoadVolts
    one: float
    every: float
    coils: int
    limit: float | None


@dataclass(frozen=True)
class SupplyTotal:
    """One supply output pair, its rating, and the total of the loads that it feeds.

    `unit` is "A" on DC and "VA" on AC. `rating` is the value that states
    the pair's rating, or None when nothing states one. `limit` is the
    rating in `unit`. It is an `Unusable` with the reason when the rating
    can't be given in `unit`, and None when nothing states a rating. `counted` holds
    the counted loads, and `left` the loads that are not counted, each with
    its reason. Both are in the order of their text. `inrush` is None when
    the pair is no transformer's, or when no counted load states an inrush.
    When `total` is only an upper limit, `sure` has the total of loads that
    are surely on together (`currents.most_at_once()`).
    """

    pair: Pair
    unit: Literal["A", "VA"]
    rating: Value | None
    limit: float | Unusable | None
    total: float
    counted: tuple[LoadVolts, ...]
    left: tuple[LeftOut, ...]
    inrush: Inrush | None
    sure: SupplyTotal | None = None


def supply_totals(model: Model) -> list[SupplyTotal]:
    """Return every supply output pair, in declaration order, with its total.

    The first call works them out and keeps them on the model.
    """
    if model.totals is None:
        model.totals = _supply_totals(model)
    return model.totals


def _supply_totals(model: Model) -> list[SupplyTotal]:
    worked = voltages(model)
    found = worked.pairs
    texts = {
        key: pair.rec.tag
        if sum(k[0] == key[0] for k in found) == 1
        else f"{pair.rec.tag} {pair.parts[0]}/{pair.parts[1]}"
        for key, pair in found.items()
    }
    unit: dict[tuple[int, int], Literal["A", "VA"]] = {
        key: "VA" if pair.voltage.ac and not pair.voltage.dc else "A" for key, pair in found.items()
    }
    counted: dict[tuple[int, int], list[tuple[LoadVolts, float]]] = {k: [] for k in found}
    listed: dict[tuple[int, int], list[LeftOut]] = {k: [] for k in found}
    for load in worked.loads:
        across = load.across
        if across is not None and len(across.pairs) == 1 and not across.rails:
            # Only this pair gives the voltage. A pair that shares a point, such as
            # a second supply on the same 0 V, carries none of the load's current.
            (key,) = across.pairs
            if key in worked.lines:
                continue
            # A draw through a bus is that of a module's electronics.
            resistive = load.rec.resistive and load.bus is None
            volts = found[key].voltage
            share = (
                None
                if load.draw is None
                else normalize(load.draw, unit[key], volts, resistive=resistive)
            )
            match share:
                case int() | float():
                    counted[key].append((load, share))
                case Unusable(reason=reason):
                    listed[key].append(left_out(load, "unusable draw", reason))
                case None:
                    listed[key].append(left_out(load, "no draw"))
                case other:
                    assert_never(other)
            continue
        carrier = load.carrier
        nodes = (
            []
            if carrier is None
            else [model.collected.pin(carrier[0], pin) for pin in pins_of(*carrier)]
        )
        points = {model.point_of[n] for n in nodes if n in model.point_of}
        near = {f.pair for p in points for f in worked.feeds.get(p, ()) if f.pair in found}
        if carrier is None:
            # Only a draw through a bus with no host that fits has no carrier.
            assert load.bus is not None and isinstance(load.bus.host, Unusable)
            why = load.bus.host.reason
        elif across is None and load.bus is not None:
            why = f"the build can't tell the voltage across {carrier[0].tag}.{carrier[1]}"
            why += ", which powers it"
        elif across is None:
            why = "the build can't tell the voltage across it"
        else:
            near |= across.pairs & found.keys()
            givers = [texts[p] if p in texts else worked.lines[p].rec.tag for p in across.pairs]
            givers += ["rails " + "/".join(rails) for rails in across.rails]
            givers.sort()
            if len(givers) == 1:
                why = f"its voltage comes from {givers[0]}"
            else:
                why = f"{', '.join(givers[:-1])} and {givers[-1]} feed it at once"
        if load.bus is not None and not near and (carrier is None or across is None):
            # No pair feeds a point of the host's part, or no host fits, so the build can't
            # tell which pair the draw is on. Every pair lists it, so that none drops it.
            near = set(found)
        for key in near:
            elsewhere = across is not None and key not in across.pairs
            kind: Why = "other source" if elsewhere else "not told"
            listed[key].append(left_out(load, kind, why))
    totals = []
    for key, pair in found.items():
        rating = next(
            (v for v in pair.rec.values if v.kind == "rating" and set(v.parts) == set(pair.parts)),
            None,
        )
        limit = None if rating is None else normalize(rating.quantity, unit[key], pair.voltage)
        shares = dict(sorted(counted[key], key=lambda x: load_text(x[0])))
        node = model.collected.pin(pair.rec, pair.rec.parts[pair.parts[0]].pin_names[0])
        point = model.point_of.get(node, -1)
        off = {x: left_out(x, "apart") for x in shares}
        most, least = (
            SupplyTotal(
                pair=pair,
                unit=unit[key],
                rating=rating,
                limit=limit,
                total=sum((shares[x] for x in loads), 0.0),
                counted=tuple({load_text(load): load for load in loads}.values()),
                left=tuple(in_order([*listed[key], *(off[x] for x in shares.keys() - {*loads})])),
                inrush=_inrush(pair, sum(shares.values()), [*shares.items()]),
            )
            for loads in most_at_once(model, shares, point=point)
        )
        totals.append(least if least.total >= most.total else replace(most, sure=least))
    return totals


def _inrush(pair: Pair, total: float, loads: list[tuple[LoadVolts, float]]) -> Inrush | None:
    """Return what the coils among *loads* take on *pair* for a moment, or None.

    *loads* are the loads that *total* counts, each with its share.
    """
    # What each coil takes beyond its share of the total.
    more = {
        load: load.draw.inrush - share
        for load, share in sorted(loads, key=lambda x: name_order(x[0].text))
        if isinstance(load.draw, VA) and load.draw.inrush is not None
    }
    if not more or not any(isinstance(x, Transform) for x in pair.rec.parts.values()):
        return None
    limit = next(
        (
            v.quantity.sealed
            for v in pair.rec.values
            if v.kind == "inrush" and {*v.parts} == {*pair.parts} and isinstance(v.quantity, VA)
        ),
        None,
    )
    closing = max(more, key=lambda x: more[x])
    return Inrush(closing, total + more[closing], total + sum(more.values()), len(more), limit)
