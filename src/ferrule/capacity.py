"""Work out the current through each output of a `Group`, and through the group's common.

The current through an output is the sum of the currents of the loads that
draw current from a point that a walk reaches, through the pins that
`current_pins()` gives. The walk starts from the far pin of each pole of
the output, the pin that is not a common pin. It follows wires, terminals,
jumpers and the poles of Through parts, open or closed. It crosses a pole
only from the side where a row enters it to the side where the row leaves
it, so it goes downstream only. It crosses an output of a group from its
common pin to its far pin. The walk never crosses a pole that no row
passes, and never enters a point that a rail or a supply output is on.
Every load counts as on at once (design §7, "Capacity"), so nothing here
guesses a contact's state. The common carries the sum of the loads that
any output of the group feeds, each load once.

A load that states no current the build can use is listed as not counted.
So is each pole that no row passes on a point that the walk reaches,
because the loads behind it may be missing from the sum. Each listing
gives the reason, such as "SV1.coil: states no draw". A load with a
known current or draw that the walk reaches is either counted or
listed. So a part with no pin to count its draw through, such as a two-wire
switch, is listed, and so is a load whose only reached pin is its
Return pin. Nothing here reports a finding. The capacity check
(checks/capacity.py) reads the result.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import assert_never

from ferrule.built import BuiltCurrent, BuiltLimit
from ferrule.data import max_row
from ferrule.parts import Group, Through
from ferrule.project import DeviceRec
from ferrule.quantities import Unusable
from ferrule.resolve import Model
from ferrule.volts import LoadVolts, normalize, pins_of, voltages


@dataclass(frozen=True)
class GroupCurrents:
    """One group of a device, its ratings, and the current through each output and its common.

    An input group has no ratings and no currents. `loads` maps each load
    that the group feeds, written as `load_text()` writes it, to the load.
    """

    rec: DeviceRec
    name: str
    group: Group
    per_point: BuiltLimit | Unusable | None
    per_common: BuiltLimit | Unusable | None
    currents: tuple[BuiltCurrent, ...]
    common: BuiltCurrent | None
    loads: dict[str, LoadVolts]


def limit(rec: DeviceRec, group: Group, each: str) -> BuiltLimit | Unusable | None:
    """Return the rating of *group* per *each*, "point" or "common".

    The group's `per_point=` or `per_common=` comes first. Otherwise the build
    reads the data row `output_max_per_point` or `output_max_per_common` of
    the device's part number. Return None when neither states a rating, and
    an Unusable when `normalize()` can't give the rating in amps.
    """
    stated = group.per_point if each == "point" else group.per_common
    if stated is not None and group.at is not None:
        source = f"{group.at.file}:{group.at.line}"
    else:
        row = None if rec.part is None else max_row(rec.part, f"output_max_per_{each}")
        if row is None:
            return None
        stated, source = row[0], row[1].cite
    match normalize(stated, "A", None):
        case int() | float() as amps:
            return BuiltLimit(amps, source)
        case Unusable() as unusable:
            return unusable
        case other:
            assert_never(other)


def load_text(load: LoadVolts) -> str:
    """Return *load* as the built project writes it: "SV1.coil"."""
    return f"{load.rec.tag}.{load.part}"


def carried(
    name: str | None, loads: list[LoadVolts], unseen: list[str] | None = None
) -> BuiltCurrent:
    """Return the current that *loads* draw together, with what it counts and does not count.

    A load that states no draw is not counted, and its text reads
    "SV1.coil: states no draw". Neither is a load whose draw gives no
    current, and its text gives the reason: "SV1.coil: watts on AC give no
    current, so state VA or amps". Neither is anything in *unseen*:
    a pole that no row passes, or a load with a draw that the walk reaches
    and does not count. Those texts follow the loads.
    """
    known: list[tuple[str, float]] = []
    unknown: list[str] = []
    for load in sorted(loads, key=load_text):
        match load.amps:
            case int() | float() as amps:
                known.append((load_text(load), amps))
            case Unusable(reason=reason):
                unknown.append(f"{load_text(load)}: {reason}")
            case None:
                unknown.append(f"{load_text(load)}: states no draw")
            case other:
                assert_never(other)
    return BuiltCurrent(
        name,
        sum((amps for _, amps in known), 0.0),
        tuple(text for text, _ in known),
        (*unknown, *(unseen or ())),
    )


@dataclass(frozen=True)
class _Flow:
    """The direction of every pole of the model, as links between points.

    `after` maps a point to the points that the walk may go on to across a
    pole: from the side where a row enters the pole to the side where the
    row leaves it. Across an output of a group, the walk goes from its common
    pin to its far pin, whether a row or a `.pin()` places the output.
    `unpassed` maps a point to the poles on
    it that no row passes, written "FU1.path: no row passes it".
    """

    after: dict[int, set[int]]
    unpassed: dict[int, list[str]]


def _flow(model: Model) -> _Flow:
    col = model.collected
    after: dict[int, set[int]] = {}
    unpassed: dict[int, list[str]] = {}

    def onward(a: int, b: int) -> None:
        pa, pb = model.point_of.get(a), model.point_of.get(b)
        if pa is not None and pb is not None and pa != pb:
            after.setdefault(pa, set()).add(pb)

    for a, b in col.steps:
        onward(a, b)
    stepped = {frozenset(step) for step in col.steps}
    for rec in model.project.devices:
        common = {
            name: set(group.common)
            for group in rec.groups.values()
            if group.output
            for name in group.parts
        }
        for name, part in rec.parts.items():
            if not isinstance(part, Through):
                continue
            for nc, poles in ((False, part.poles), (True, part.nc)):
                for x, y in poles:
                    a, b = col.pin(rec, x.name), col.pin(rec, y.name)
                    if name in common:
                        onward(*((a, b) if x.name in common[name] else (b, a)))
                        continue
                    pa, pb = model.point_of.get(a), model.point_of.get(b)
                    if pa is None or pb is None or pa == pb or frozenset((a, b)) in stepped:
                        continue
                    text = f"{'~' if nc else ''}{rec.tag}.{name}: no row passes it"
                    for p in (pa, pb):
                        if text not in unpassed.get(p, []):
                            unpassed.setdefault(p, []).append(text)
    return _Flow(after, unpassed)


def current_pins(rec: DeviceRec, name: str) -> tuple[str, ...]:
    """Return the pins by which the current of part *name* of *rec* meets the circuit.

    For an output of a group, they are the far pin of each pole, the one
    that is not a common pin, so that the walk starts there. For any other
    part, they are the pins that its voltage is measured on (`pins_of`),
    less its Return pins and the pins of its poles, except a Supply pin. So
    a prox's path counts through BN, never through BK or BU. A load counts
    on a point only through these pins. A part with none, such as a
    two-wire switch, has no pin to count its draw through.
    """
    part = rec.parts[name]
    group = next((g for g in rec.groups.values() if g.output and name in g.parts), None)
    if group is not None and isinstance(part, Through):
        return tuple(
            b.name if a.name in group.common else a.name for a, b in (*part.poles, *part.nc)
        )
    poles = (*part.poles, *part.nc) if isinstance(part, Through) else ()
    passing = {pin.name for pole in poles for pin in pole if pin.function != "Supply"}
    return tuple(
        p for p in pins_of(rec, name) if p not in passing and rec.pins[p].function != "Return"
    )


def group_currents(model: Model) -> list[GroupCurrents]:
    """Return every group of every device, in declaration order, with its currents.

    The first call works them out and keeps them on the model.
    """
    if model.currents is None:
        model.currents = _group_currents(model)
    return model.currents


@dataclass(frozen=True)
class Reach:
    """What a walk downstream reads: the poles' direction, the source points and the loads.

    `sources` holds the index of each point that a rail or a supply output
    is on. `on` maps a point's index to the loads that draw current from it.
    `drawn` lists each load with a known current or draw, the points that
    its draw flows through, and why it is listed when the walk reaches one
    of those points but does not count it.
    """

    flow: _Flow
    sources: set[int]
    on: dict[int, list[LoadVolts]]
    drawn: list[tuple[LoadVolts, set[int], str]]

    def walk(self, starts: set[int], blocked: set[tuple[int, int]] | None = None) -> set[int]:
        """Return the points that the walk reaches from *starts*, *starts* included.

        The walk never crosses from a point to the next one when *blocked*
        holds the pair.
        """
        queue = sorted(starts - self.sources)
        seen = set(queue)
        for at in queue:
            for nxt in sorted(self.flow.after.get(at, ())):
                if nxt not in seen and nxt not in self.sources and (at, nxt) not in (blocked or ()):
                    seen.add(nxt)
                    queue.append(nxt)
        return seen

    def fed(self, seen: set[int]) -> tuple[list[LoadVolts], list[str]]:
        """Return the loads that draw current from the points in *seen*, and what is not counted.

        What is not counted is each pole that no row passes on one of the
        points, and each load with a known draw that the walk reaches and
        does not count.
        """
        fed = list({id(x): x for p in sorted(seen) for x in self.on.get(p, ())}.values())
        # Every load with a known draw that the walk reaches is counted or listed.
        skipped = {
            why
            for load, points, why in self.drawn
            if points & seen and all(load is not x for x in fed)
        }
        poles = {t for p in seen for t in self.flow.unpassed.get(p, ())}
        return fed, sorted(poles | skipped)


def reach(model: Model) -> Reach:
    """Return what a walk downstream in *model* reads."""
    col = model.collected
    # A rail or a supply output feeds its own loads, so the walk never enters its point.
    sources = {p.index for p in model.points if p.sources}
    # The loads that draw current from each point, by the point's index.
    on: dict[int, list[LoadVolts]] = {}
    # Each load's draw flows through its current pins and its Return pins, or else all its pins.
    drawn: list[tuple[LoadVolts, set[int], str]] = []
    for load in voltages(model).loads:
        if load.carrier is None:
            continue
        # A draw through a host's bus flows through the pins of the host's part.
        rec, part = load.carrier
        pins = current_pins(rec, part)
        for pin in pins:
            point = model.point_of.get(col.pin(rec, pin))
            if point is not None and all(load is not x for x in on.get(point, [])):
                on.setdefault(point, []).append(load)
        if load.draw is None:
            continue
        measured = pins_of(rec, part)
        returns = [p for p in measured if rec.pins[p].function == "Return"]
        flows = (*pins, *returns) if pins else measured
        nodes = [col.pin(rec, p) for p in flows]
        points = {model.point_of[n] for n in nodes if n in model.point_of}
        why = "only its Return is on this point" if pins else "no pin to count its draw through"
        drawn.append((load, points, f"{load_text(load)}: {why}"))
    return Reach(_flow(model), sources, on, drawn)


def _group_currents(model: Model) -> list[GroupCurrents]:
    col = model.collected
    downstream = reach(model)
    found = []
    for rec in model.project.devices:
        for name, group in rec.groups.items():
            if not group.output:
                found.append(GroupCurrents(rec, name, group, None, None, (), None, {}))
                continue
            currents = []
            every: list[LoadVolts] = []
            missed: set[str] = set()
            for part in group.parts:
                nodes = [col.pin(rec, p) for p in current_pins(rec, part)]
                starts = {model.point_of[n] for n in nodes if n in model.point_of}
                fed, unseen = downstream.fed(downstream.walk(starts))
                currents.append(carried(part, fed, unseen))
                every += [x for x in fed if all(x is not y for y in every)]
                missed.update(unseen)
            found.append(
                GroupCurrents(
                    rec,
                    name,
                    group,
                    limit(rec, group, "point"),
                    limit(rec, group, "common"),
                    tuple(currents),
                    carried(None, every, sorted(missed)),
                    {load_text(x): x for x in every},
                )
            )
    return found
