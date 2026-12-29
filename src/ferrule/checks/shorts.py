"""The check for contacts that short a supply while they are closed."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator, Mapping, Set
from functools import reduce

from ferrule.checks._common import connection_at, joined, source_text
from ferrule.checks.contactors import never_both
from ferrule.checks.signals import signal_of
from ferrule.collected import Node
from ferrule.connect import side_code, side_name
from ferrule.currents import Link, Net, Sides, Source, either, narrow, net_in
from ferrule.feeders import Side
from ferrule.findings import Finding, Where, finding, site
from ferrule.hints import Code, Hint, spread
from ferrule.model import Model
from ferrule.movers import coil_of, throw_of
from ferrule.opened import paths_in
from ferrule.parts import Contact, Through
from ferrule.project import DeviceRec, name_order

STEPS = 2000
"""How many steps the search takes from one source, at most."""

Pole = tuple[DeviceRec, str, int]
"""A device, the name of its part, and the place of the pole among the NO and then the NC poles."""

Way = tuple[Source, Sides, tuple[Link, ...]]
"""A source at the end of a path, the state that closes the path, and its open contacts."""

Coil = tuple[DeviceRec, str, frozenset[int]]
"""What `coil_of()` returns."""


def short_when_closed(model: Model) -> list[Finding]:
    """Report each set of contacts, and of parts that stay closed, that joins two sides of one supply.

    The potential of a source goes through a closed contact, switch or output
    as through a wire, and stops at a load. Fuses, breakers, disconnects and
    parts that only pass current are closed (`feeders.Side.closed`). A message
    names one only when closed parts alone short the supply.

    The finding is a warning. It is an error when only fuses, breakers,
    overloads and disconnects are on the path, because these surely conduct.
    `Feeders.refuses` refuses most of these shorts before their rows are
    joined. This check finds the ones that it can't see, such as a short
    through two places where rows meet, or through a `.pin()`. A `Through` of
    a user's own type may be a contact, so it gives a warning.

    These get no finding:

    - Contacts that no position of one coil, lever or button closes together,
      such as the NO and the NC contact of one relay.
    - Contacts of two relays whose coils never have power together, and those
      of a relay whose coil has no power at all (`_can_be`).
    - Two contactors that are on together, when the check `contactors-both-on`
      looks at them or they have a mechanical interlock.
    - Contacts between the test outputs of a safety relay (`channels`).
    - Contacts between two supplies, such as two main breakers on one bus.
    - The secondary of a current transformer, which closes through an overload
      or a meter.

    Each state gets one finding, for the first two sides that it shorts. A
    state that closes all that an earlier one closes gets none.

    Some types don't say what moves their contacts, such as a drum switch with
    a `Contact` for each pole. The message then says that the drawing doesn't
    show whether two such contacts close together.

    A warning can be wrong about a relay that must be off, such as R2 when one
    switch feeds R1 and R2. The check doesn't look for power at its coil.

    The search takes the paths with the fewest contacts first, and stops after
    `STEPS` steps from one source. So it can miss a short through many contacts
    of a large tangle. It also misses one through a source of another supply.
    """
    net, apart = net_in(model), never_both(model)
    recs = {id(rec): rec for rec in model.project.devices}
    # A transmitter that its loop powers limits the current, so no path goes through one.
    poles = {
        link: (recs[rec], name, i)
        for (rec, name, i), link in net.links.items()
        if signal_of(recs[rec], name) is None
    }
    coils = {x.side[0]: coil for x, pole in poles.items() if (coil := coil_of(*pole[:2]))}
    found: list[tuple[Sides, Finding]] = []
    for a in net.by_rank(net.points_on):
        if any(x.device is not None and x.device.channels for x in _nodes(model, net, a)):
            continue
        for b, need, links in _shorts(net, a, poles.keys(), paths_in(model).closed):
            way = [poles[link] for link in links]
            # The devices that must be on. A contactor that is off has its NC contacts closed.
            on = (poles[link] for link in links if 0 not in link.side[1])
            hosts = {id(rec.named_part(name)[0]) for rec, name, _ in on}
            if (
                not any(_asks(need, less) for less, _ in found)
                and not any(len(hosts & each) > 1 for each in apart)
                and _can_be(model, net, need, coils)
            ):
                hot = [coils[x][:2] for x in _on(need, coils)]
                found.append((need, _finding(model, net, (a, b), way, hot)))
    return [each for _, each in found]


def _shorts(
    net: Net, source: Source, links: Set[Link], closed: Mapping[int, Set[Source]]
) -> Iterator[Way]:
    """Yield each way through *links* from *source* to a source that it shorts with.

    *closed* holds the sources that reach each point when every contact is
    closed. The search skips a point that no other side of the supply reaches.
    """
    starts = sorted(net.points_on[source], key=net.order_of)
    others = {x for x in net.points_on if net.start.one_supply(source, x)}
    seen: dict[int, list[Sides]] = {}
    queue = deque[tuple[int, Sides, tuple[Link, ...]]]((x, Sides(), ()) for x in starts)
    for _ in range(STEPS):
        if not queue:
            return
        at, need, way = queue.popleft()
        if any(_asks(need, less) for less in seen.get(at, ())):
            continue
        seen.setdefault(at, []).append(need)
        if at in net.sources and at not in starts:
            yield from ((x, need, way) for x in net.by_rank(net.sources[at] & others))
            continue
        for other, link in net.next.get(at, ()):
            if link not in links or others.isdisjoint(closed.get(other, ())):
                continue
            after = need if link.closed else narrow(need, link.side)
            # A branch with no source in it leads nowhere.
            if after is not None and net.out.get(other) != at:
                step = other, after, way if link.closed else (*way, link)
                (queue.appendleft if after == need else queue.append)(step)


def _asks(need: Sides, less: Sides) -> bool:
    """Say whether the state *need* closes all that *less* closes."""
    return all(narrow(need, side) == need for side in less)


def _unlisted(way: list[Pole]) -> set[str]:
    """Return the contacts of *way* that share a device whose type doesn't say what moves them."""
    alone: dict[int, set[str]] = {}
    for rec, name, i in way:
        part = rec.parts[name]
        own = throw_of(rec, name, nc=False)[0] == (id(rec), "part", name)
        if isinstance(part, Contact) and own:
            text = side_name(rec, name, nc=i >= len(part.poles))
            alone.setdefault(id(rec), set()).add(text)
    return {text for texts in alone.values() if len(texts) > 1 for text in texts}


def _on(need: Sides, coils: dict[int, Coil]) -> list[int]:
    """Return the movers in *coils* whose coil has power in the state *need*."""
    return [x for x, spots in need if x in coils and spots <= coils[x][2]]


def _can_be(model: Model, net: Net, need: Sides, coils: dict[int, Coil]) -> bool:
    """Say whether every coil that is on in the state *need* can have power at the same time.

    If every path from a coil to a source passes one contact, the coil needs
    that contact closed, such as an NC contact of another relay. A coil that
    no source reaches is never on.
    """
    done: set[int] = set()
    while on := [x for x in _on(need, coils) if x not in done]:
        done.add(on[0])
        rec, name, _ = coils[on[0]]
        for pin in rec.parts[name].pin_names:
            at = model.point_of.get(model.collected.pin(rec, pin))
            steps = () if at is None else net.walk([at], Sides())
            needs = {x: each for x, _, each in steps if x in net.sources}
            if not needs:
                return False
            for side in reduce(either, needs.values()):
                if (after := narrow(need, side)) is None:
                    return False
                need = after
    return True


def _nodes(model: Model, net: Net, source: Source) -> list[Node]:
    """Return the rails and the output pins that *source* stands for."""
    points = [model.points[at] for at in net.points_on[source]]
    return [model.collected.nodes[n] for point in points for n in point.sources]


def _finding(
    model: Model,
    net: Net,
    ends: tuple[Source, Source],
    way: list[Pole],
    coils: list[tuple[DeviceRec, str]],
) -> Finding:
    """Return the finding that *way* shorts *ends* while *coils* are on.

    It is an error when every part of *way* surely conducts.
    """
    each = [_nodes(model, net, end) for end in ends]
    # The 0 V or the neutral comes last, as in "P to N".
    each.sort(
        key=lambda nodes: any(x.minus or (x.rail is not None and x.rail.neutral) for x in nodes)
    )
    one, two = (min((source_text(model, x.index) for x in on), key=name_order) for on in each)
    codes: dict[str, Code] = {}
    sites: dict[Where, str] = {}
    for rec, name, i in sorted(way, key=lambda x: (name_order(side_name(*x[:2], False)), x[2])):
        part = rec.parts[name]
        assert isinstance(part, Through)
        nc = i >= len(part.poles)
        codes[side_name(rec, name, nc)] = side_code(rec, name, nc)
        pins = [pin.name for pin in (*part.poles, *part.nc)[i]]
        sites.setdefault(_written(model, rec, name, pins), " to ".join(map(rec.pin_text, pins)))
    sides = [Side(rec, name, nc=False) for rec, name, _ in way]
    fixed = all(side.carries or side.by_hand for side in sides)
    short = f"closed together short {one} to {two}"
    if len(codes) == 1:
        short = f"shorts {one} to {two} when it is closed"
    series = spread([*codes.values()], last=" and ")
    hint = Hint("put a load in series with ", series, ", or connect one side to another point")
    if len(coils) > 1:
        # Only the user knows which two of three contactors change over.
        on = {rec.part_text(name): rec.part_code(name) for rec, name in coils}
        hint = Hint(
            "put an NC contact of one in series with the coil of another, so that ",
            spread([on[text] for text in sorted(on, key=name_order)], last=" and "),
            " are never on together. If they may be on together, put a load in series, or connect "
            "one side to another point",
        )
    frames = (site(where, label) for where, label in sites.items())
    problem = f"{joined([*codes])} {short}, with no load between."
    if all(side.closed for side in sides):
        problem = f"{one} reaches {two} through {joined([*codes])}, with no load between."
    if unlisted := _unlisted(way):
        names = joined(sorted(unlisted, key=name_order))
        problem += f" The drawing does not show whether {names} close together."
        rest = "use a type that says what moves them, such as Selector"
        hint = Hint(hint, f". If they never close together, {rest}")
    level = "error" if fixed else "warning"
    return finding("short-when-closed", *frames, problem=problem, hint=hint, level=level)


def _written(model: Model, rec: DeviceRec, name: str, pins: list[str]) -> Where:
    """Return the `.pin()` of the last of *pins* that has one, or else a row through *name*."""
    host, called = rec.named_part(name)
    own = [c for c in model.connections if c.decl is not None and c.decl.device in (rec, host)]
    nodes = [model.collected.pin(rec, pin) for pin in reversed(pins)]
    places = [[connection_at(c) for c in own if node in (c.a, c.b)] for node in nodes]
    rows = [x.where for x, *_ in model.collected.passes if (x.device, x.part) == (host, called)]
    first = next(filter(None, (*places, rows)), [rec.where])
    return min(first, key=lambda x: (x.file, x.line, x.col))
