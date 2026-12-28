"""The points that no row feeds and where loads meet, such as the middle of a star."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from itertools import combinations
from typing import NamedTuple

from ferrule.checks._common import joined
from ferrule.collected import Node
from ferrule.connect import groups
from ferrule.feeders import supply_of
from ferrule.findings import Finding, Frame, Level, finding
from ferrule.hints import Hint, Words
from ferrule.parts import Load, Through
from ferrule.project import DeviceRec, name_order, py_name
from ferrule.resolve import Model
from ferrule.view import through_poles
from ferrule.volts import Feed, between, spread, voltages


class Way(NamedTuple):
    """A way from a point through part *part* of *rec* to another point. `resists` is no load.

    `at` is the point that the part is connected to there, and `end` stands
    for all the points that are joined to it (`Ways.near`).
    """

    rec: DeviceRec
    part: str
    resists: bool
    end: int
    at: int


@dataclass(frozen=True)
class Ways:
    """The ways from each point, with the points that closed contacts and fuses join as one.

    `near` maps a point to the one that stands for all that are joined to it.
    `sources` maps a point to the points with a source that feed it. Neither
    looks past a part that resists.
    """

    near: Callable[[int], int]
    sources: dict[int, frozenset[int]]
    each: dict[int, list[Way]]


def not_fed(model: Model, node: int, at: Frame, hint: Words) -> Finding | None:
    """Return the `not-fed` finding at *node*, which no row feeds, or None (`meeting()`)."""
    level, ways = meeting(model, node)
    if level is None:
        return None
    if level == "warning":
        relays = [(way.rec, way.rec.relay_of(way.part)) for way in ways]
        found = {py_name(rec.tag) if relay is None else relay.text for rec, relay in relays}
        names = sorted(found, key=name_order)
        if len(names) > 4:
            # A bar can join dozens of loads.
            names[3:] = [f"{len(names) - 3} more"]
        meet = f"{joined(names)} meet" if len(names) > 1 else f"windings of {names[0]} meet"
        at = replace(at, label=f"{at.label}, where {meet}")
        on_purpose = "if this is a connection in series or in star on purpose, leave it as it is; "
        hint = Hint(on_purpose, "otherwise it needs a line or a return: ", hint)
    return finding("not-fed", at, hint=hint, level=level)


def meeting(model: Model, node: int) -> tuple[Level | None, list[Way]]:
    """Return the level of the finding at *node*, which no row feeds, and the ways from there.

    A way leads through a load with two leads, one winding, or a part that
    resists. Its far end is the point behind that part. The level depends on
    the voltage between two far ends:

    - None where only parts that resist meet, between two points, as in the
      middle of a snubber. Nothing there needs a feed.
    - None when the build knows a voltage, and a resistor or a capacitor is
      needed to reach both ends, as at a dropping resistor. None too in a
      star, whose loads lead to three lines. When the supply has a neutral,
      only the windings of one load are a star, because other loads can be on
      a neutral bar that nobody fed.
    - An error when no two far ends can differ. There is one far end, or the
      far ends are on two supplies, or they are lines of one DC supply that
      has a neutral.
    - A warning at any other point. The loads can be in series, or a feed is
      missing. The build can also lack the voltage: at a far end that nobody
      fed, on a supply with no `volts=`, between the rails of a DC supply
      that has three or more, or between two outputs of one device.

    A load at a point that no current can pass always has a finding. For None,
    a source feeds each of two far ends without this point, and the build knows
    the voltage between them. So with every contact closed, current flows from
    one to the other through here. The one exception is a capacitor on DC,
    which counts as a way although it passes no steady current.
    """
    start, found = model.point_of.get(node), _ways(model)
    if start is None or start in found.sources:
        return "error", []
    ways = found.each.get(found.near(start), [])
    if all(way.resists for way in ways) and len({way.at for way in ways}) > 1:
        return None, ways
    points = {way.end: found.sources.get(way.end, ()) for way in ways}
    fed, nodes = voltages(model).feeds, model.collected.nodes
    feeds = {end: frozenset(x for at in on for x in fed.get(at, ())) for end, on in points.items()}
    sources = {
        end: [nodes[n] for at in on for n in model.points[at].sources] for end, on in points.items()
    }
    with_neutral = {rail.supply_names for rail in model.project.rails if rail.neutral}

    def known(*ends: frozenset[Feed]) -> bool:
        return all(
            any(between(x, y) is not None for x in a for y in b) for a, b in combinations(ends, 2)
        )

    def few(ends: Iterable[int]) -> list[frozenset[Feed]]:
        """Return the feeds of each of *ends*, and at most three times the same ones.

        A bar can join a hundred loads from one line. No test asks for more than three ends.
        """
        return [x for x, n in Counter(feeds[end] for end in ends).items() for _ in range(min(n, 3))]

    def one_side(x: Node, y: Node) -> bool:
        """Say whether there is surely no voltage between the sources *x* and *y*."""
        if x is y or model.one_source(x.index, y.index) or supply_of(x) != supply_of(y):
            return True
        volts = [n.rail.voltage for n in (x, y) if n.rail is not None and not n.rail.neutral]
        dc = [v for v in volts if v is not None and v.dc and not v.ac]
        return len(dc) == 2 and supply_of(x) in with_neutral

    if all(
        a and b and all(one_side(x, y) for x in a for y in b)
        for a, b in combinations(sources.values(), 2)
    ):
        return "error", ways
    loads = [way for way in ways if not way.resists]
    ends = few({way.end for way in loads})
    if not any(known(*two) for two in combinations(ends, 2)):
        if any(known(*two) for two in combinations(few(feeds), 2)):
            return None, ways
    windings = len({(id(way.rec), way.part) for way in loads}) == 1
    lines = [
        frozenset(x for x in end if not x.neutral and (windings or x.supply not in with_neutral))
        for end in ends
    ]
    star = any(known(*three) for three in combinations(lines, 3))
    return None if star else "warning", ways


def _ways(model: Model) -> Ways:
    """Return the ways from each point. The first call finds them and keeps them on the model."""
    if model.ways is None:
        devices = model.project.devices
        sources = {p.index: frozenset({p.index}) for p in model.points if p.sources}
        wires, resist = [], set()
        for pins, (a, b, (index, name, _), _) in through_poles(model):
            if devices[index].parts[name].resists:
                resist.add(pins)
            elif a not in sources and b not in sources:
                # Past a source, the two contactors of a reversing starter would join L1 and L3.
                wires.append((a, b))
        near = groups(wires)
        each: dict[int, list[Way]] = {}
        for rec in devices:
            for name, part in rec.parts.items():
                poles, resists = [], isinstance(part, Through)
                if isinstance(part, Load):
                    poles = part.windings or [part.pins] * (len(part.pins) == 2)
                elif isinstance(part, Through) and part.resists:
                    poles = [*part.poles, *part.nc]
                for pole in poles:
                    on = [model.point_of.get(model.collected.pin(rec, pin.name)) for pin in pole]
                    for x, y in (on, on[::-1]):
                        if x is not None and y is not None and near(x) != near(y):
                            way = Way(rec, name, resists, near(y), y)
                            each.setdefault(near(x), []).append(way)
        model.ways = Ways(near, spread(model, sources, frozenset(resist)), each)
    return model.ways
