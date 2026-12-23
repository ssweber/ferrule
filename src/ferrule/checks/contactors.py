"""The checks on contactors that feed the same point, and on what else feeds that point."""

from __future__ import annotations

from collections.abc import Iterable
from itertools import combinations

from ferrule.checks._common import connection_at, joined
from ferrule.feeders import Feeders, Side
from ferrule.findings import Finding, Where, finding
from ferrule.project import DeviceRec
from ferrule.resolve import Model
from ferrule.rules import coils
from ferrule.view import device_views

Pole = tuple[int, int]
"""The line pin and the load pin of a pole."""


def contactors_both_on(model: Model) -> list[Finding]:
    """Warn about each pair of contactors whose main poles feed the same point.

    An overload, a breaker or a fuse may stand between a contactor and that point.
    The warning goes away when the coil circuit of each contactor has an NC
    contact of the other in series. A contactor with no coil, or with a coil
    that has no power, counts as lacking the contact. A pair that a mechanical
    interlock's rule already reports gets no second warning.

    A soft starter counts as a contactor. It gets no warning with a contactor
    that feeds the motor from the same lines, because that contactor only
    bypasses it.
    """
    col = model.collected
    views = device_views(model)
    view_of = {id(rec): view for rec, view in zip(model.project.devices, views, strict=True)}
    # A device with no pins that has a rule, mounted on both contactors, is a mechanical interlock.
    interlocks = [
        {id(host) for host in rec.hosts}
        for rec in model.project.devices
        if rec.check is not None and not rec.pins and id(rec) in col.fits
    ]
    found: list[Finding] = []
    feeders = Feeders(model.project, col)
    starters = sorted(feeders.starters, key=lambda c: (c[0].tag, _spot(c[0].where)))
    for (one, pins), (two, others) in combinations(starters, 2):
        if not _feeds(model, feeders, pins) & _feeds(model, feeders, others):
            continue
        soft = not (one.contactor and two.contactor)
        if soft and feeders.same_lines(id(one), id(two)):
            continue
        missing: list[str] = []
        warned = False
        for host, other in ((one, two), (two, one)):
            powered, unbroken = coils(view_of[id(host)], view_of[id(other)])
            warned = warned or bool(unbroken)
            if unbroken or not powered:
                supply = "coil" if host.contactor else "control supply"
                missing.append(
                    f"an NC contact of {other.tag} in series with the {supply} of {host.tag}"
                )
        interlocked = any({id(one), id(two)} <= hosts for hosts in interlocks)
        if not missing or (warned and interlocked):
            continue
        uses = [_use(model, one, pins), _use(model, two, others)]
        found.append(
            finding(
                "contactors-both-on",
                *sorted(uses, key=_spot),
                problem=f"{one.tag} and {two.tag} feed the same point. "
                "Make sure that they cannot be on at the same time.",
                hint=f"put {joined(missing)}",
                level="warning",
            )
        )
    return found


def kept_live(model: Model) -> list[Finding]:
    """Report each contactor and soft starter whose load side is live while it is open.

    Fuses, breakers and overloads lead from its load side to a line of the
    supply that also feeds its line side. Neither way passes another
    contactor. The way may pass a disconnect that stands ahead of the
    contactor too, such as the main one.

    A right drawing can have something else there, so it gets no finding: a
    disconnect, with or without fuses, that a person closes to bypass the
    contactor, a second supply, a battery, a transformer or a drive.

    The check reads only the connections that the resolver kept. The resolver
    already drops rows that would do this at a terminal or at the line side
    of a part, and reports them as `rows-joined` or `contact-twice`.
    """
    feeders = Feeders(model.project, model.collected)
    at, sides = model.point_of, feeders.sides

    def names(poles: Iterable[Pole]) -> str:
        return joined([*dict.fromkeys(sides[frozenset(pole)].text for pole in poles)])

    found = []
    for rec, pins in feeders.starters:
        ways: list[tuple[int, str, tuple[Pole, ...], list[Pole]]] = []
        for a, b in model.collected.poles:
            # One point on both sides is a `bypassed` finding.
            if b in pins and {a, b} <= at.keys() and at[a] != at[b]:
                ahead = _lines(model, feeders.closed, a)
                passed = {
                    id(sides[frozenset(pole)].rec) for _, way in ahead.values() for pole in way
                }
                stay = [x for x in feeders.closed if not x[2].by_hand or id(x[2].rec) in passed]
                for supply, (line, way) in _lines(model, stay, b).items():
                    if supply in ahead and way:
                        # What also stands ahead of the contactor is not at fault.
                        own = [p for p in way if id(sides[frozenset(p)].rec) not in passed]
                        ways.append((b, line, way, own or [*way]))
                        break
        if not ways:
            continue
        texts = [
            f"{line} reaches {model.text(b)} through {names(reversed(way))}."
            for b, line, way, _ in ways
        ]
        part = names(own[-1] for *_, own in ways)
        beside = {n for *_, own in ways for pole in own for n in pole}
        lands = [connection_at(c) for c in model.connections if beside & {c.a, c.b}]
        found.append(
            finding(
                "rows-joined",
                *sorted({_use(model, rec, pins), min(lands, key=_spot)}, key=_spot),
                problem=f"{' '.join(texts)} So the load side of {rec.tag} is live while "
                f"{rec.tag} is open.",
                hint=f"put a contactor in series with {part}, or connect {part} to a point that "
                f"{rec.tag} does not feed",
            )
        )
    return found


def _lines(
    model: Model, closed: list[tuple[int, int, Side]], pin: int
) -> dict[tuple[str, ...], tuple[str, tuple[Pole, ...]]]:
    """Return the nearest line of each supply that the poles *closed* join to *pin*.

    With each line stand the poles on the way to it. The key is the names of
    the supply's rails.
    """
    at = model.point_of
    ways: dict[int, tuple[Pole, ...]] = {at[pin]: ()}
    walk = [at[pin]]
    for point in walk:
        for a, b, _ in closed:
            if at.get(a) == point and at.get(b, point) not in ways:
                ways[at[b]] = (*ways[point], (a, b))
                walk.append(at[b])
    lines: dict[tuple[str, ...], tuple[str, tuple[Pole, ...]]] = {}
    for point, way in ways.items():
        for rail in [model.collected.nodes[n].rail for n in model.points[point].rails]:
            if rail is not None and rail.supply_names and not rail.neutral:
                lines.setdefault(rail.supply_names, (rail.name, way))
    return lines


def _use(model: Model, rec: DeviceRec, pins: set[int]) -> Where:
    """Return the first place where a row passes through *rec* to one of its load pins *pins*."""
    uses = [el.where for el, _, end in model.collected.passes if end in pins]
    return min(uses or [rec.where], key=_spot)


def _feeds(model: Model, feeders: Feeders, pins: set[int]) -> set[int]:
    """Return the points that the load pins *pins* feed.

    They are the points that the pins are on, and those past the overloads,
    breakers and fuses after them.
    """
    at = model.point_of
    found = {at[n] for n in pins if n in at}
    ways = [(at[a], at[b]) for a, b in feeders.carried if a in at and b in at]
    ways += [(b, a) for a, b in ways]
    while more := {b for a, b in ways if a in found} - found:
        found |= more
    return found


def _spot(where: Where) -> tuple[str, int, int]:
    return (where.file, where.line, where.col)
