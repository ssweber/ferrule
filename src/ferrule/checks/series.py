"""The points where only loads meet, such as the middle of a star or of two loads in series."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import replace

from ferrule.checks._common import joined
from ferrule.findings import Finding, Frame, finding
from ferrule.hints import Hint, Words
from ferrule.parts import Load, Through
from ferrule.project import name_order, py_name
from ferrule.resolve import Model
from ferrule.volts import voltages

# What lies between two points when it is no load. No load has such a name.
WIRE, RESISTS = "<wire>", "<resists>"


def reach(
    after: Mapping[int, Collection[int]], start: Iterable[int], without: int | None = None
) -> set[int]:
    """Return the nodes that the steps in *after* lead to from *start*, with *start*.

    No way goes through the node *without*.
    """
    queue = list(start)
    seen = {*queue} if without is None else {*queue, without}
    while queue:
        for node in after.get(queue.pop(), ()):
            if node not in seen:
                seen.add(node)
                queue.append(node)
    return seen - {without}


def not_fed(model: Model, node: int, at: Frame, hint: Words) -> Finding | None:
    """Return the `not-fed` finding at *node*, or None when current passes *node* through loads.

    Three heaters in star, two loads in series, and a resistor and a
    capacitor in series each meet at a point that no wire feeds. Current
    passes such a point when two ways lead from it to two ends of one
    supply. The two ways share no other point, and each one passes a load or
    a part that resists. Every contact counts as closed. The result is then:

    - None when the ways lead to three lines of a supply without a neutral, as
      from the middle of a star.
    - None when only the windings of one load meet there, as in a motor whose
      leads are joined in star.
    - None when one of the ways has to start through a part that resists, as
      in a snubber or a divider.
    - A warning at any other point. Its loads are in series or in star, on
      purpose or because a feed or a return is missing. For example, the point
      can be a neutral bar that nobody fed, with loads from all three lines.

    The error stays when all the ways lead to one end of the supply, as from
    a neutral bar that nobody fed. A load with three leads or more is no way,
    because each of its leads needs a line.
    """
    start = model.point_of.get(node)
    error = finding("not-fed", at, hint=hint)
    if start is None:
        return error
    here, links = {start}, _links(model)
    wires = {a: [b for b, between in to.items() if WIRE in between] for a, to in links.items()}
    zone = reach(wires, here)
    sources = {point.index: point.sources for point in model.points if point.sources}
    if not sources.keys().isdisjoint(zone):
        return error
    near = reach(links, here)
    ends: dict[object, set[int]] = {}
    for x in near & sources.keys():
        rails = [rail for n in sources[x] if (rail := model.collected.nodes[n].rail) is not None]
        pairs = {feed.pair for feed in voltages(model).feeds.get(x, ())}
        for supply in {rail.supply_names for rail in rails} | pairs:
            if supply:
                ends.setdefault(supply, set()).add(x)

    def two_ways(links: Mapping[int, Collection[int]], found: set[int]) -> bool:
        """Say whether two ways that share no point lead to *found*: no single point cuts it off."""
        return all(found & reach(links, here, x) for x in near - here)

    first = {b: between for b, between in links.get(start, {}).items() if between != {RESISTS}}
    with_neutral = {rail.supply_names for rail in model.project.rails if rail.neutral}
    passed, star = set[int](), False
    for supply, found in ends.items():
        if two_ways(links, found):
            star |= len(found) > 2
            if len(found) > 2 and supply not in with_neutral:
                return None
            if not two_ways({**links, start: first}, found):
                return None
            passed |= found
    if not passed:
        return error
    loads = set[str]()
    for a in zone:
        for b, between in links.get(a, {}).items():
            if passed & reach(links, {b}, start):
                loads |= between - {WIRE, RESISTS}
    if len(loads) == 1:
        return None
    how = "in star there" if star else "in series through it"
    label = f"{at.label}, and {joined(sorted(loads, key=name_order))} are {how}"
    on_purpose = "if that is on purpose, leave it as it is; otherwise land it on the return of the "
    hint = Hint(on_purpose, "supply, or ", hint)
    return finding("not-fed", replace(at, label=label), hint=hint, level="warning")


def _links(model: Model) -> dict[int, dict[int, set[str]]]:
    """Return the points next to each point, each with what lies between the two.

    That is the name of each load, `RESISTS` for a pole that resists, and
    `WIRE` for any other pole. Nothing leads on from a point with a source.
    """
    links: dict[int, dict[int, set[str]]] = {}
    for rec in model.project.devices:
        for name, part in rec.parts.items():
            if isinstance(part, Load):
                poles = part.windings or ((part.pins,) if len(part.pins) == 2 else ())
                relay = rec.relay_of(name)
                between = py_name(rec.tag) if relay is None else relay.text
            elif isinstance(part, Through):
                poles, between = (*part.poles, *part.nc), RESISTS if part.resists else WIRE
            else:
                continue
            for pole in poles:
                on = [model.point_of.get(model.collected.pin(rec, pin.name)) for pin in pole]
                for a, b in (on, on[::-1]):
                    if a is not None and b is not None and not model.points[a].sources:
                        links.setdefault(a, {}).setdefault(b, set()).add(between)
    return links
