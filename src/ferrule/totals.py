"""Work out the total load on each supply output pair, such as PWS1's + and - or T1's X1 and X2.

A supply output pair is the two parts of a device that its stated voltage
is between (`volts.supply_pairs()`). A load counts on a pair when the voltage
across the load comes from that pair alone (`Across.pairs`). Every load
counts as on at once (design §7, "Capacity").

- On DC, the total is in amps.
- On AC, the total is in volt-amps.

`volts.normalize()` turns each draw and each rating into that unit, or
gives the reason it can't. Each load that a pair gives its voltage to is
either counted or listed as not counted, with the reason. A load with no
draw is listed. A load that two sources feed at once, or whose voltage the
build can't tell, is listed on each pair that feeds one of its points. A
`<family>_draw` data row of a part number whose type has no such part or
`Bus` is listed on every pair, because the build can't tell which supply
feeds it.

A draw that a device takes through its host's bus (`Bus`) has the voltage
across the host's part, so it counts on the pair that the host's part
counts on. A host's part that only rails feed counts on no pair, and
neither does the draw. When the build can't tell the voltage across the
host's part, the draw is listed on each pair that feeds a point of that
part. When no pair feeds one, or the declaration names no host that fits,
the draw is listed on every pair.

Nothing here reports a finding. The capacity check (checks/capacity.py)
reads the result.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, assert_never

from ferrule.capacity import load_text
from ferrule.data import ratings
from ferrule.quantities import Unusable, Value
from ferrule.resolve import Model
from ferrule.volts import LoadVolts, Pair, normalize, pins_of, voltages


@dataclass(frozen=True)
class SupplyTotal:
    """One supply output pair, its rating, and the total of the loads that it feeds.

    `unit` is "A" on DC and "VA" on AC. `rating` is the value that states
    the pair's rating, or None when nothing states one. `limit` is the
    rating in `unit`. It is an `Unusable` with the reason when the rating
    can't be given in `unit`, and None when nothing states a rating. `counted` maps
    each counted load, written as `load_text()` writes it, to the load.
    `uncounted` lists the loads that are not counted, each with its reason,
    in sorted order.
    """

    pair: Pair
    unit: Literal["A", "VA"]
    rating: Value | None
    limit: float | Unusable | None
    total: float
    counted: dict[str, LoadVolts]
    uncounted: tuple[str, ...]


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
    listed: dict[tuple[int, int], set[str]] = {k: set() for k in found}
    for load in worked.loads:
        across = load.across
        if across is not None and len(across.pairs) == 1 and not across.rails:
            # Only this pair gives the voltage. A pair that shares a point, such as
            # a second supply on the same 0 V, carries none of the load's current.
            (key,) = across.pairs
            share = (
                None if load.draw is None else normalize(load.draw, unit[key], found[key].voltage)
            )
            match share:
                case int() | float():
                    counted[key].append((load, share))
                case Unusable(reason=reason):
                    listed[key].add(f"{load_text(load)}: {reason}")
                case None:
                    listed[key].add(f"{load_text(load)}: states no draw")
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
        near = {f.pair for p in points for f in worked.feeds.get(p, ()) if f.pair is not None}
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
            near |= across.pairs
            givers = [texts[p] for p in across.pairs]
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
            listed[key].add(f"{load_text(load)}: {why}")
    for rec in model.project.devices:
        families = {name.split("[", 1)[0] for name in (*rec.parts, *rec.bus)}
        for row in ratings(rec.part) if rec.part is not None else ():
            family = row.name.removesuffix("_draw")
            if row.name.endswith("_draw") and family not in families:
                text = (
                    f"{rec.tag}.{family}: no part of {rec.tag} takes this draw, "
                    "so the build can't tell which supply feeds it"
                )
                for key in found:
                    listed[key].add(text)
    totals = []
    for key, pair in found.items():
        rating = next(
            (v for v in pair.rec.values if v.kind == "rating" and set(v.parts) == set(pair.parts)),
            None,
        )
        limit = None if rating is None else normalize(rating.quantity, unit[key], pair.voltage)
        loads = sorted(counted[key], key=lambda x: load_text(x[0]))
        totals.append(
            SupplyTotal(
                pair=pair,
                unit=unit[key],
                rating=rating,
                limit=limit,
                total=sum((share for _, share in loads), 0.0),
                counted={load_text(load): load for load, _ in loads},
                uncounted=tuple(sorted(listed[key])),
            )
        )
    return totals
