"""Work out the current through each part that states a rating in amps and that no other module checks.

There are two kinds of rated part:

- A Source part, such as the output of a drive. The rating is the current
  that each of its lines may carry. A line is one pin, or the pins that the
  device joins inside.
- A Through part, such as the poles of a soft starter or the contact of a
  solid-state relay. The rating is the current that each pole may carry.

Other modules check the ratings of a supply output pair (totals.py), of a
fuse or a breaker (protection.py), of a group with `per_point=`
(capacity.py) and of a contactor in horsepower (motors.py). A range that an
overload can be set to is no rating.

Each line and each pole gets two currents:

- The *sure* current is that of one load, or of loads on the same points.
  Each of them goes off when the whole part opens, so it gets its power
  through the part alone.
- The *most* current adds every load that the line or the pole may carry, as
  if all of them were on at once with one power factor (phasors.py). It
  counts a load that can also get power another way, such as a motor with a
  bypass. In a neutral, the currents of loads on different lines cancel in
  part. When contacts turn some of those loads off, the neutral can carry
  more than this sum, and the build doesn't report that.

The current of a load in a pole follows from the sources that the load
stands across, and never from the way that a row runs. The build can't tell
the direction of a load when contacts can put it on different sources, or
when phasors.py can't place them. The *most* current is then a plain sum,
which is never too low.

The build counts no current for these loads:

- a load that states no current that the build can use, such as a motor
  with only `hp=`;
- a load with more than three leads, when the pole feeds only one of two
  leads on a line. The lead of a motor in delta carries less than the
  current on the nameplate;
- a load on two lines and the neutral, in a pole of the neutral.

Two poles of one part between the same two points share the current, so
the build checks neither. It checks no output pin that shares a point with
another output pin or with a rail either.

Nothing here reports a finding. The check in checks/rated.py reads the result.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Set
from dataclasses import dataclass
from typing import Literal

from ferrule.opened import Paths, Pole, Source, by_name, paths_in, poles_of, supplied
from ferrule.parts import Source as Output
from ferrule.parts import Through, is_output_pair
from ferrule.phasors import Places, Share, Sum, direction, largest, plain, potentials, total
from ferrule.project import DeviceRec
from ferrule.protection import rating_of
from ferrule.quantities import HP, VA, Unusable, Value
from ferrule.resolve import Model
from ferrule.volts import LoadVolts, normalize, spread, voltages

Doubt = Literal[
    "no supply", "other supply", "pins", "unknown angles", "angles", "voltages", "together"
]
"""Why a current is unsure.

- "no supply": the build finds no supply across a load.
- "other supply": a load can also get its current another way.
- "pins": the rating is in VA, and nothing shows that the three pins of the
  output are three lines.
- "unknown angles": the build can't tell the angles between the currents, so
  it added them in full.
- "angles": the loads are not in phase.
- "voltages": a load with three leads or more gets several voltages, so its
  leads may carry different currents.
- "together": the loads are on different points, so they may not be on at
  the same time.
"""


@dataclass(frozen=True)
class Rated:
    """The parts of a device that share one rating, and the largest currents of their lines or poles.

    `amps` is the rating in amps, or an `Unusable` with the reason. The
    module docstring describes `sure` and `most`. `doubt` says why `most` is
    unsure, and `doubtful` lists the loads that make it so. `unstated` lists
    the motors that the parts may carry and that state no current.
    """

    rec: DeviceRec
    parts: tuple[str, ...]
    rating: Value
    amps: float | Unusable
    sure: Sum
    most: Sum
    doubt: Doubt
    doubtful: tuple[LoadVolts, ...]
    unstated: tuple[LoadVolts, ...]

    @property
    def supplies(self) -> bool:
        """Whether the parts are outputs, and not sets of poles."""
        return isinstance(self.rec.parts[self.parts[0]], Output)


@dataclass(frozen=True)
class _Branch:
    """One line of an output, or one pole.

    `points` are the points that it may carry current to or from. `sources`
    are those that the current may flow from. `opened` holds the sources
    that reach each point without the branch. `lines` holds the lines of the
    output, or is None for a pole. A load on an output counts by those lines
    alone, because its other supplies feed it at other times.
    """

    points: Set[int]
    sources: frozenset[Source]
    opened: dict[int, frozenset[Source]]
    lines: frozenset[Source] | None = None


def rated(model: Model) -> list[Rated]:
    """Return the parts that the module docstring describes, one entry for each rating."""
    found: list[Rated] = []
    at: dict[Source, Places] | None = None
    for rec in model.project.devices:
        shared: dict[int, tuple[Value, list[str]]] = {}
        for name, part in rec.parts.items():
            rating = rating_of(rec, name)
            if rating is None or _checked(rec, name, rating):
                continue
            if isinstance(part, Output | Through):
                shared.setdefault(id(rating), (rating, []))[1].append(name)
        for rating, names in shared.values():
            at = _places(model) if at is None else at
            found.append(_worked(model, at, rec, tuple(names), rating))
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


def _places(model: Model) -> dict[Source, Places]:
    """Return the potential of each source in each supply that it belongs to."""
    places = potentials(model)
    found: dict[Source, Places] = {}
    for point, on in paths_in(model).sources.items():
        for source in on:
            for node in model.points[point].sources:
                found.setdefault(source, {}).update(places.get(model.joined.get(node, node), {}))
    return found


def _worked(
    model: Model,
    at: dict[Source, Places],
    rec: DeviceRec,
    names: tuple[str, ...],
    rating: Value,
) -> Rated:
    """Return the currents of the parts *names* of *rec*, which share *rating*.

    *at* holds the places of each source.
    """
    paths = paths_in(model)
    dead = {id(load) for load, ends, _ in paths.loads if not supplied(ends, paths.closed)}
    off: set[int] = set()
    unstated: list[LoadVolts] = []
    sure = most = Sum()
    for name in names:
        whole, branches = _branches(model, rec, name)
        off |= {
            id(load)
            for load, ends, _ in paths.loads
            if supplied(ends, paths.closed) - supplied(ends, whole)
        }
        for branch in branches:
            near = [x for x in paths.loads if x[1] & branch.points]
            unstated += [x for x, *_ in near if x.amps is None and _is_motor(x)]
            shares: list[Share] = []
            same: dict[frozenset[int], list[Share]] = {}
            for load, ends, _ in near:
                share = _share(paths, at, branch, load, ends)
                if share is None:
                    continue
                shares.append(share)
                mixed = share.phasor is None and len(ends) > 2 and load.mixed
                if id(load) in off and not mixed:
                    # Loads on the same points are in phase, so these shares need no direction.
                    same.setdefault(frozenset(ends), []).append(Share(load, share.amps))
            sure = largest([sure, *(plain(group) for group in same.values())])
            most = largest([most, total(shares)])
    lines, shown = voltages(model).lines, voltages(model).three_phase
    output = next((k for k, x in lines.items() if x.rec is rec and (x.part,) == names), None)
    volts = None if output is None else lines[output].voltage
    amps = normalize(rating.quantity, "A", volts, three_phase=output in shown)
    pins = output is not None and output not in shown and isinstance(rating.quantity, VA)
    if pins:
        most, sure = largest([most, sure]), Sum()
    doubt: Doubt = "together"
    if pins:
        doubt = "pins"
    elif most.angles == "known":
        doubt = "angles"
    elif most.angles == "unknown":
        # A current on DC has no angle, and the sum is the plain one there too.
        dc = all(x.across is not None and x.across.voltage.dc for x in most.loads)
        doubt = "together" if dc else "unknown angles"
    elif len(most.loads) == 1:
        doubt = "voltages"
    doubtful = most.loads
    if lost := [x for x in most.loads if id(x) in dead]:
        doubt, doubtful = "no supply", by_name(lost)
    elif kept := [x for x in most.loads if id(x) not in off]:
        doubt, doubtful = "other supply", by_name(kept)
    return Rated(rec, names, rating, amps, sure, most, doubt, doubtful, by_name(unstated))


def _is_motor(load: LoadVolts) -> bool:
    return load.bus is None and load.part in load.rec.motors


def _branches(
    model: Model, rec: DeviceRec, name: str
) -> tuple[dict[int, frozenset[Source]], Iterator[_Branch]]:
    """Return the sources that reach each point without part *name*, and each line or pole of it."""
    paths = paths_in(model)
    part = rec.parts[name]
    if isinstance(part, Through):
        crossed = {_pins(model, pole) for pole in poles_of(rec, [name], nc=True)}
        return spread(model, paths.sources, crossed), _poles(model, rec, name, part)
    nodes = [model.collected.pin(rec, pin) for pin in part.pin_names]
    points = [model.point_of[n] for n in nodes if n in model.point_of]
    lines = frozenset().union(*(paths.sources.get(p, frozenset()) for p in points))
    return _without(model, lines), _lines(model, nodes, lines)


def _without(model: Model, away: frozenset[Source]) -> dict[int, frozenset[Source]]:
    """Return the sources that reach each point when the sources in *away* go away."""
    kept = {p: on for p, on in paths_in(model).sources.items() if not on & away}
    return spread(model, kept)


def _lines(model: Model, pins: list[int], lines: frozenset[Source]) -> Iterator[_Branch]:
    """Yield each line of an output with the nodes *pins* that shares its points with no other source."""
    paths = paths_in(model)
    own = {model.joined.get(n, n) for n in pins}
    for line in sorted(lines, key=lambda x: x.number):
        points = [p for p, on in paths.sources.items() if line in on]
        # Two pins on one point share the current, as two poles in parallel do.
        nodes = {model.joined.get(n, n) for p in points for n in model.points[p].sources}
        if len(nodes) == 1 and nodes <= own:
            fed = {p for p, on in paths.closed.items() if line in on}
            yield _Branch(fed, frozenset({line}), _without(model, frozenset({line})), lines)


def _pins(model: Model, pole: Pole) -> frozenset[int]:
    """Return the nodes of the two pins of *pole*."""
    rec, name, number = pole
    part = rec.parts[name]
    assert isinstance(part, Through)
    return frozenset(model.collected.pin(rec, pin.name) for pin in (*part.poles, *part.nc)[number])


def _poles(model: Model, rec: DeviceRec, name: str, part: Through) -> Iterator[_Branch]:
    """Yield each pole of *part* that no other pole of it is in parallel with."""
    paths = paths_in(model)
    pins = [_pins(model, pole) for pole in poles_of(rec, [name], nc=True)]
    ends = [frozenset(model.point_of.get(n) for n in two) for two in pins]
    count = Counter(ends)
    for two, points in zip(pins, ends, strict=True):
        on = {p for p in points if p is not None}
        if len(on) == 2 == len(points) and count[points] == 1:
            brings = frozenset().union(*(paths.closed.get(p, frozenset()) for p in on))
            opened = spread(model, paths.sources, {two})
            yield _Branch(paths.behind.get(frozenset(on), set()), brings, opened)


def _share(
    paths: Paths, at: dict[Source, Places], branch: _Branch, load: LoadVolts, ends: set[int]
) -> Share | None:
    """Return the current of *load* in *branch*, or None when the module docstring says it isn't counted.

    *ends* holds the points of the load, and *at* the places of each source.
    """
    if not isinstance(load.amps, int | float):
        return None
    near = ends & branch.points
    on = {end: paths.closed.get(end, frozenset()) for end in ends}
    if branch.lines is not None:
        on = {end: sources & branch.lines for end, sources in on.items()}
    lost = frozenset().union(*(on[end] - branch.opened.get(end, frozenset()) for end in near))
    brought = lost or frozenset().union(*(on[end] & branch.sources for end in near))
    if len(ends) > 3 and any(on[end] & brought for end in ends - near):
        return None
    amps, every = float(load.amps), frozenset().union(*on.values())
    neutral = brought and all(0 in at.get(x, {}).values() for x in brought)
    if neutral and len(ends) > 2 and len(every) > 2:
        return None
    # A load with three ends or more is on every source that it reaches, whichever
    # contacts are closed. Contacts can put a load with two ends on different sources.
    clear = len(ends) > 2 or all(len(sources) == 1 for sources in on.values())
    if not clear or len(brought) != 1 or len(every) < 2:
        return Share(load, amps)
    (source,) = brought
    found = direction(at.get(source, {}), [at.get(x, {}) for x in every - brought])
    return Share(load, amps) if found is None else Share(load, amps, *found)
