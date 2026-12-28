"""The points where only loads meet, such as the middle of a star or of two loads in series."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping

from ferrule.findings import Finding, Frame, finding
from ferrule.hints import Hint, Words
from ferrule.parts import Load, Through
from ferrule.resolve import Model
from ferrule.volts import voltages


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
    a part that resists. Every contact counts as closed.

    The finding stays when all the ways lead to one end of the supply, as
    from a neutral bar that nobody fed. When the ways lead to two lines and
    not to the neutral of the same supply, the loads can be in star or the
    feed from the neutral can be missing. The finding is then a warning. A
    load with three leads or more is no way, because each of its leads needs
    a line. The check doesn't compare the voltages of the loads. So it says
    nothing about two loads in series that are each made for the whole voltage.
    """
    start = model.point_of.get(node)
    error = finding("not-fed", at, hint=hint)
    if start is None:
        return error
    links, wires = _links(model)
    sources = {point.index: point.sources for point in model.points if point.sources}
    if not sources.keys().isdisjoint(reach(wires, {start})):
        return error
    near = reach(links, {start})
    ends: dict[object, set[int]] = {}
    for x in near & sources.keys():
        rails = [model.collected.nodes[n].rail for n in sources[x]]
        pairs = {feed.pair for feed in voltages(model).feeds.get(x, ())}
        for supply in {rail.supply_names for rail in rails if rail is not None} | pairs:
            if supply:
                ends.setdefault(supply, set()).add(x)
    neutrals = []
    for supply, found in ends.items():
        # There are two ways that share no point when the supply is still in reach without any
        # one point.
        if len(found) > 1 and all(found & reach(links, {start}, x) for x in near - {start}):
            missing = [r for r in model.project.rails if r.neutral and r.supply_names == supply]
            on = {model.collected.nodes[n].rail for x in found for n in sources[x]}
            if not missing or missing[0] in on:
                return None
            neutrals.append(missing[0])
    if not neutrals:
        return error
    neutral = min(neutrals, key=lambda rail: rail.name)
    star = Hint("if the loads here are in star or in series without ", neutral.code)
    return finding(
        "not-fed", at, hint=Hint(star, ", leave it as it is; otherwise ", hint), level="warning"
    )


def _links(model: Model) -> tuple[dict[int, set[int]], dict[int, set[int]]]:
    """Return the points next to each point past a load or a pole, and past a pole that drops no voltage.

    Nothing leads on from a point with a source.
    """
    links: dict[int, set[int]] = {}
    wires: dict[int, set[int]] = {}
    for rec in model.project.devices:
        for part in rec.parts.values():
            if isinstance(part, Load):
                poles = part.windings or ((part.pins,) if len(part.pins) == 2 else ())
            else:
                poles = (*part.poles, *part.nc) if isinstance(part, Through) else ()
            for pole in poles:
                on = [model.point_of.get(model.collected.pin(rec, pin.name)) for pin in pole]
                for a, b in (on, on[::-1]):
                    if a is None or b is None or model.points[a].sources:
                        continue
                    links.setdefault(a, set()).add(b)
                    if isinstance(part, Through) and not part.resists:
                        wires.setdefault(a, set()).add(b)
    return links, wires
