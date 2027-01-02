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
The common carries the sum of the loads that any output of the group feeds,
each load once.

`current_of()` in opened.py then corrects the sum. It takes the largest sum
that one position of the contacts gives. It leaves out a load that the output
never carries, and it counts the loads whose current surely returns through
the output, such as a sinking one.

A load that states no current the build can use is listed as not counted.
So is each pole that no row passes on a point that the walk reaches,
because the loads behind it may be missing from the sum. Each listing
gives the reason, such as "SV1.coil: states no draw". A load with a
known current or draw that the walk reaches is either counted or
listed, unless the output never carries it. So a part with no pin to
count its draw through, such as a two-wire switch, is listed, and so is a
load whose only reached pin is its Return pin, when `current_of()` does not
count it. Nothing here reports a finding. The capacity check (checks/capacity.py) reads the result.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, assert_never

from ferrule.built import BuiltCurrent, BuiltLimit
from ferrule.circuit import PoleKey, poles_of
from ferrule.model import Model
from ferrule.parts import Group, Through
from ferrule.project import DeviceRec
from ferrule.quantities import Unusable
from ferrule.volts import LoadVolts, normalize, pins_of, voltages

Why = Literal[
    "no draw",
    "unusable draw",
    "return only",
    "not passed",
    "other source",
    "not told",
    "not added",
    "apart",
]
"""Why a total leaves a load out.

- "no draw": the load states none.
- "unusable draw": the build can't give the stated draw in the total's unit.
- "return only": only the load's Return is on the points that the walk reaches.
- "not passed": it is a pole that no row passes, so the loads behind it are missing.
- "other source": the load's voltage comes from another source. The load only
  shares a point with the supply.
- "not told": the build can't tell that the load draws from here.
- "not added": the load's current passes here, but the build can't tell how
  much of it adds to the sum.
- "apart": the load is never on together with all the loads of the sum, such
  as one on the other throw of a contact.
"""

REASONS: dict[Why, str] = {
    "no draw": "states no draw",
    "not added": "the build can't tell how much of its current adds to this sum",
    "apart": "no position of the contacts turns it on together with all the loads in this sum",
}
"""What `left_out()` writes when its caller gives no text of its own."""


@dataclass(frozen=True, eq=False)
class LeftOut:
    """A load that a total leaves out, or a pole that no row passes, with the reason.

    `rec` and `part` name the load or the pole, and `nc` says that the pole
    is a normally closed one. `why` is the kind of reason, and `reason` is
    the text that says it, such as "states no draw". `load` is None for a
    pole.
    """

    rec: DeviceRec
    part: str
    why: Why
    reason: str
    load: LoadVolts | None = None
    nc: bool = False

    @property
    def name(self) -> str:
        """The load or the pole, such as "SV1.coil" or "R1.k[1].nc"."""
        pole = self.why == "not passed"
        mark = self.rec.side_mark(self.part, self.nc) if pole else ""
        return self.rec.listed_part(self.part) + mark

    @property
    def text(self) -> str:
        """The listing in the built project, such as "SV1.coil: states no draw"."""
        return f"{self.name}: {self.reason}"


@dataclass(frozen=True)
class Current:
    """The current through one output of a group, its common, or a pole, with the loads as data.

    `part` is as in `BuiltCurrent`. `counted` holds the loads whose current
    is in `amps`, and `left` what `amps` leaves out. `returns` is True when
    the counted loads are returning loads (opened.py). When `amps` is only an
    upper limit, `sure` is a current that surely flows in one position of the
    contacts (`currents.most_at_once()`).
    """

    part: str | None
    amps: float
    counted: tuple[LoadVolts, ...]
    left: tuple[LeftOut, ...]
    returns: bool = False
    sure: Current | None = None

    @property
    def doubtful(self) -> bool:
        """Whether `amps` is an upper limit, or counts returning loads while another current passes here.

        The two currents may add up or cancel.
        """
        return bool(self.sure) or self.returns and any(x.why == "not added" for x in self.left)

    @property
    def built(self) -> BuiltCurrent:
        """The current as the built project writes it."""
        counted = tuple(load_text(load) for load in self.counted)
        return BuiltCurrent(self.part, self.amps, counted, tuple(x.text for x in self.left))


@dataclass(frozen=True)
class GroupCurrents:
    """One group of a device, its ratings, and the current through each output and its common.

    An input group has no ratings and no currents.
    """

    rec: DeviceRec
    name: str
    group: Group
    per_point: BuiltLimit | Unusable | None
    per_common: BuiltLimit | Unusable | None
    currents: tuple[Current, ...]
    common: Current | None


def limit(group: Group, each: str) -> BuiltLimit | Unusable | None:
    """Return the rating of *group* per *each*, "point" or "common".

    It is the group's `per_point=` or `per_common=`, from the device type or
    its part class. Return None when the group states no rating, and an
    Unusable when `normalize()` can't give the rating in amps.
    """
    stated = group.per_point if each == "point" else group.per_common
    if stated is None or group.at is None:
        return None
    source = f"{group.at.file}:{group.at.line}"
    match normalize(stated, "A", None):
        case int() | float() as amps:
            return BuiltLimit(amps, source)
        case Unusable() as unusable:
            return unusable
        case other:
            assert_never(other)


def load_text(load: LoadVolts) -> str:
    """Return *load* as the built project writes it: "SV1.coil"."""
    return load.rec.listed_part(load.part)


def in_order(left: Iterable[LeftOut]) -> list[LeftOut]:
    """Return *left* in the order of its text, with each text once."""
    return [x for _, x in sorted({x.text: x for x in left}.items())]


def left_out(load: LoadVolts, why: Why, reason: str = "") -> LeftOut:
    """Return the listing of *load*, which a total leaves out."""
    return LeftOut(load.rec, load.part, why, reason or REASONS[why], load)


def carried(name: str | None, loads: list[LoadVolts], unseen: list[LeftOut]) -> Current:
    """Return the current that *loads* draw together, with what it counts and does not count.

    A load that states no draw is not counted, and its text reads
    "SV1.coil: states no draw". Neither is a load whose draw gives no
    current, and its text gives the reason: "SV1.coil: watts on AC give no
    current, so state VA or amps". Neither is anything in *unseen*:
    a pole that no row passes, or a load with a draw that the walk reaches
    and does not count. Those follow the loads.
    """
    known: list[tuple[LoadVolts, float]] = []
    left: list[LeftOut] = []
    for load in sorted(loads, key=load_text):
        match load.amps:
            case int() | float() as amps:
                known.append((load, amps))
            case Unusable(reason=reason):
                left.append(left_out(load, "unusable draw", reason))
            case None:
                left.append(left_out(load, "no draw"))
            case other:
                assert_never(other)
    total = sum((amps for _, amps in known), 0.0)
    return Current(name, total, tuple(load for load, _ in known), (*left, *unseen))


@dataclass(frozen=True)
class _Flow:
    """The direction of every pole of the model, as links between points.

    `after` maps a point to the points that the walk may go on to across a
    pole: from the side where a row enters the pole to the side where the
    row leaves it. Across an output of a group, the walk goes from its common
    pin to its far pin, whether a row or a `.pin()` places the output.
    `unpassed` maps a point to the poles on
    it that no row passes, written "FU1.poles: no row passes it".
    """

    after: dict[int, set[int]]
    unpassed: dict[int, list[LeftOut]]


def _flow(model: Model) -> _Flow:
    col = model.collected
    after: dict[int, set[int]] = {}
    unpassed: dict[int, list[LeftOut]] = {}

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
                left = LeftOut(rec, name, "not passed", "no row passes it", nc=nc)
                for x, y in poles:
                    a, b = col.pin(rec, x.name), col.pin(rec, y.name)
                    if name in common:
                        onward(*((a, b) if x.name in common[name] else (b, a)))
                        continue
                    pa, pb = model.point_of.get(a), model.point_of.get(b)
                    if pa is None or pb is None or pa == pb or frozenset((a, b)) in stepped:
                        continue
                    for p in (pa, pb):
                        if left not in unpassed.get(p, []):
                            unpassed.setdefault(p, []).append(left)
    return _Flow(after, unpassed)


def current_pins(rec: DeviceRec, name: str) -> tuple[str, ...]:
    """Return the pins by which the current of part *name* of *rec* meets the circuit.

    For an output of a group, they are the far pin of each pole, the one
    that is not a common pin, so that the walk starts there. For any other
    part, they are the pins that its voltage is measured on (`pins_of`),
    less its Return pins and the pins of its poles, except a Supply pin. So
    a 3-wire sensor's power counts through BN, never through BU. A load counts
    on a point only through these pins. A part with none, such as a
    two-wire switch, has no pin to count its draw through. A resistor counts on its poles.
    """
    part = rec.parts[name]
    group = next((g for g in rec.groups.values() if g.output and name in g.parts), None)
    if group is not None and isinstance(part, Through):
        return tuple(
            b.name if a.name in group.common else a.name for a, b in (*part.poles, *part.nc)
        )
    through = isinstance(part, Through) and not part.resists
    poles = (*part.poles, *part.nc) if through else ()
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
    its draw flows through, and its listing when the walk reaches one of
    those points but does not count it.
    """

    flow: _Flow
    sources: set[int]
    on: dict[int, list[LoadVolts]]
    drawn: list[tuple[LoadVolts, set[int], LeftOut]]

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

    def fed(self, seen: set[int]) -> tuple[list[LoadVolts], list[LeftOut]]:
        """Return the loads that draw current from the points in *seen*, and what is not counted.

        What is not counted is each pole that no row passes on one of the
        points, and each load with a known draw that the walk reaches and
        does not count.
        """
        fed = list({id(x): x for p in sorted(seen) for x in self.on.get(p, ())}.values())
        # Every load with a known draw that the walk reaches is counted or listed.
        skipped = {
            left
            for load, points, left in self.drawn
            if points & seen and all(load is not x for x in fed)
        }
        poles = {left for p in seen for left in self.flow.unpassed.get(p, ())}
        return fed, in_order(poles | skipped)


def reach(model: Model) -> Reach:
    """Return what a walk downstream in *model* reads."""
    col = model.collected
    # A rail or a supply output feeds its own loads, so the walk never enters its point.
    sources = {p.index for p in model.points if p.sources}
    # The loads that draw current from each point, by the point's index.
    on: dict[int, list[LoadVolts]] = {}
    # Each load's draw flows through its current pins and its Return pins, or else all its pins.
    drawn: list[tuple[LoadVolts, set[int], LeftOut]] = []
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
        left = (
            left_out(load, "return only", "only its Return is on this point")
            if pins
            else left_out(load, "not told", "no pin to count its draw through")
        )
        drawn.append((load, points, left))
    return Reach(_flow(model), sources, on, drawn)


def _group_currents(model: Model) -> list[GroupCurrents]:
    # opened.py imports the walk from this module.
    from ferrule.opened import current_of

    col = model.collected
    downstream = reach(model)
    found = []
    for rec in model.project.devices:
        for name, group in rec.groups.items():
            if not group.output:
                found.append(GroupCurrents(rec, name, group, None, None, (), None))
                continue
            currents = []
            every: list[PoleKey] = []
            reached: set[int] = set()
            for part in group.parts:
                nodes = [col.pin(rec, p) for p in current_pins(rec, part)]
                seen = downstream.walk({model.point_of[n] for n in nodes if n in model.point_of})
                poles = poles_of(rec, [part], nc=True)
                currents.append(current_of(model, part, poles, seen))
                every += poles
                reached |= seen
            found.append(
                GroupCurrents(
                    rec,
                    name,
                    group,
                    limit(group, "point"),
                    limit(group, "common"),
                    tuple(currents),
                    current_of(model, None, every, reached),
                )
            )
    return found
