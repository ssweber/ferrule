"""The checks on contactors that feed the same point, and on what else feeds that point."""

from __future__ import annotations

from collections.abc import Iterable
from itertools import combinations

from ferrule.checks._common import connection_at, joined, soft_starter_hint
from ferrule.feeders import Feeders, Side
from ferrule.findings import Finding, Where, finding
from ferrule.parts import Contact, Part, Source, Transform
from ferrule.project import DeviceRec
from ferrule.resolve import Model
from ferrule.rules import coils
from ferrule.view import device_views

Pole = tuple[int, int]
"""The line pin and the load pin of a pole."""

Way = tuple[Pole, ...]
"""The poles that lead from one point to another."""

Starter = tuple[DeviceRec, set[int]]
"""A contactor, a soft starter or a relay, and the pins that feed the point."""


def contactors_both_on(model: Model) -> list[Finding]:
    """Warn about each pair of contactors whose main poles feed the same point.

    An overload, a breaker or a fuse may stand between a contactor and that point.
    The warning goes away when the coil circuit of each contactor has an NC
    contact of the other in series. A contactor with no coil, or with a coil
    that has no power, counts as lacking the contact. A pair that a mechanical
    interlock's rule already reports gets no second warning.

    A soft starter counts as a contactor. A contactor that feeds the motor
    from the same lines only bypasses the soft starter. So it gets no warning
    with the soft starter, or with a contactor behind the soft starter. Two
    soft starters that feed one motor get the warning.

    A relay counts as a contactor where one of its contacts leads from
    another line of the same supply to the point. From the same line, the
    contact is only a second way to turn the load on. So it gets no warning.
    """
    views = device_views(model)
    view_of = {id(rec): view for rec, view in zip(model.project.devices, views, strict=True)}
    held = [{id(host) for host in hosts} for hosts in interlocks(model)]
    found: list[Finding] = []
    for pair in _pairs(model):
        (one, pins), (two, others) = sorted(pair, key=lambda c: (c[0].tag, _spot(c[0].where)))
        missing: list[str] = []
        warned = False
        for host, other in ((one, two), (two, one)):
            powered, unbroken = coils(view_of[id(host)], view_of[id(other)])
            warned = warned or bool(unbroken)
            if unbroken or not powered:
                supply = "control supply" if host.soft_starter else "coil"
                missing.append(
                    f"an NC contact of {other.tag} in series with the {supply} of {host.tag}"
                )
        interlocked = any({id(one), id(two)} <= hosts for hosts in held)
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


def never_both(model: Model) -> list[set[int]]:
    """Return the `id()`s of each set of devices that `contactors_both_on` or an interlock covers."""
    pairs = [{id(one[0]), id(two[0])} for one, two in _pairs(model)]
    return pairs + [{id(host) for host in hosts} for hosts in interlocks(model)]


def interlocks(model: Model) -> list[tuple[DeviceRec, ...]]:
    """Return the hosts of each mechanical interlock that is mounted on two devices or more.

    The type says that it is one, with `mech_interlock = True`.
    """
    return [
        tuple(rec.hosts)
        for rec in model.project.devices
        if rec.mech_interlock and len(rec.hosts) > 1 and id(rec) in model.collected.fits
    ]


def _pairs(model: Model) -> list[tuple[Starter, Starter]]:
    """Return each pair of contactors, soft starters and relays that `contactors_both_on` looks at."""
    feeders = Feeders(model.project, model.collected)
    pairs = [
        (one, two)
        for one, two in combinations(feeders.starters, 2)
        if _feeds(model, feeders, one[1]) & _feeds(model, feeders, two[1])
        and not feeders.bypasses(id(one[0]), id(two[0]))
    ]
    return pairs + _relays_beside(model, feeders)


def _relays_beside(model: Model, feeders: Feeders) -> list[tuple[Starter, Starter]]:
    """Return each starter with each relay that feeds the same point from another line.

    The relay has a contact between that line and the point, with no other
    contact in series. A solid-state relay is left out, because it has no NC
    contact for the interlock. `short-when-closed` covers it.
    """
    at = model.point_of
    contacts: list[tuple[int, int, DeviceRec]] = []
    for a, b in model.collected.poles:
        side = feeders.sides[frozenset((a, b))]
        host = side.rec.named_on or side.rec
        coil = any(part.role == "Load" and part.default for part in host.parts.values())
        part = side.part
        moved = side.of_relay and isinstance(part, Contact) and not part.solid_state
        if coil and moved and {a, b} <= at.keys():
            contacts += [(a, b, host), (b, a, host)]
    pairs: dict[tuple[int, int], tuple[Starter, Starter]] = {}
    for rec, pins in feeders.starters:
        for line, load in _open_poles(model, pins):
            fed = _feeds(model, feeders, {load})
            for a, b, relay in contacts:
                if at[b] not in fed or relay is rec:
                    continue
                own = _lines(model, _walk(model, feeders.upstream, line))
                other = _lines(model, _walk(model, feeders.closed, a))
                if any(own[key][0] != other[key][0] for key in own.keys() & other.keys()):
                    pair = pairs.setdefault((id(rec), id(relay)), ((rec, pins), (relay, set())))
                    pair[1][1].add(b)
    return list(pairs.values())


def kept_live(model: Model) -> list[Finding]:
    """Report each contactor and soft starter whose load side is live while it is open.

    Fuses, breakers and overloads lead from its load side to a line of the
    supply that also feeds its line side. Neither way passes another
    contactor. The way may also pass any other closed part (`Side.closed`)
    that stands ahead of the contactor too, such as the main disconnect.

    So a fuse around the second of two contactors in series gets no finding.
    The build can't tell the two from two contactors beside each other, when
    one of them has its line on its load pins. That drawing is right.

    A right drawing can have something else on the load side, so it gets no
    finding: a second supply, a battery, or a disconnect, with or without
    fuses, that a person closes to bypass the contactor. A reactor that the
    contactor bypasses, as in a reduced-voltage starter, gets none either. The
    check also can't tell such a disconnect from an isolator between the
    contactor and the motor. So a fuse that lands behind the isolator gets no
    finding. A drive has a check of its own (`output_fed`). A relay contact
    beside the contactor gets the warning `contactors-both-on`.

    The check reads only the connections that the resolver kept. The resolver
    already drops rows that would do this at the line side of a part, and
    reports them as `rows-joined` or `contact-twice`.
    """
    feeders = Feeders(model.project, model.collected)
    sides = feeders.sides

    def names(poles: Iterable[Pole]) -> str:
        return joined([*dict.fromkeys(sides[frozenset(pole)].text for pole in poles)])

    found = []
    for rec, pins in feeders.starters:
        ways: list[tuple[int, str, Way, list[Pole]]] = []
        for a, b in _open_poles(model, pins):
            ahead = _lines(model, _walk(model, feeders.closed, a))
            passed = {sides[frozenset(pole)] for _, way in ahead.values() for pole in way}
            stay = [x for x in feeders.closed if _always(x[2]) or x[2] in passed]
            for supply, (line, way) in _lines(model, _walk(model, stay, b)).items():
                if supply in ahead and way:
                    # What also stands ahead of the contactor is not at fault.
                    own = [p for p in way if sides[frozenset(p)] not in passed]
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
        hint = (
            f"put a contactor in series with {part}, or connect {part} to a point that "
            f"{rec.tag} does not feed"
        )
        found.append(
            finding(
                "rows-joined",
                *sorted({_use(model, rec, pins), _lands(model, beside)}, key=_spot),
                problem=f"{' '.join(texts)} So the load side of {rec.tag} is live while "
                f"{rec.tag} is open.",
                hint=hint + soft_starter_hint(model, beside),
            )
        )
    return found


def output_fed(model: Model) -> list[Finding]:
    """Report each contactor and soft starter that connects the lines to the output of a drive.

    The output is a Source part with three pins or more, on a device whose
    input is a Transform part. The contactor and the input start from the
    same lines, with no contactor ahead of either.

    An autotransformer has the same parts. In a right drawing of a starter, a
    contactor stands ahead of its input. That one can also stand ahead of the
    contactor that feeds the motor from the lines. So a drive gets no finding
    when a contactor stands ahead of its input, or ahead of the contactor that
    leads to its output.
    """
    feeders = Feeders(model.project, model.collected)
    col, at = model.collected, model.point_of
    outputs: dict[int, tuple[int, str, set[int]]] = {}
    for rec in sorted(model.project.devices, key=lambda rec: rec.tag):
        ins = [n for n in _pins(model, rec, Transform) if n in at]
        near = {point for n in ins for point in _walk(model, feeders.closed, n)}
        for part in rec.parts.values():
            if near and isinstance(part, Source) and len(part.pins) > 2:
                pins = [col.pin(rec, pin) for pin in part.pin_names]
                outputs.update({at[n]: (n, rec.tag, near) for n in pins if n in at})
    if not outputs:
        return []
    stay = [x for x in feeders.closed if _always(x[2])]
    found = []
    for rec, pins in feeders.starters:
        met: list[tuple[str, int, str]] = []
        for a, b in _open_poles(model, pins):
            ahead = _walk(model, feeders.closed, a)
            lines = _lines(model, ahead)
            for n, drive, near in (outputs[p] for p in _walk(model, stay, b) if p in outputs):
                if lines and near & ahead.keys():
                    met.append((next(iter(lines.values()))[0], n, drive))
        if not met:
            continue
        drives = joined([*dict.fromkeys(drive for *_, drive in met)])
        texts = [f"{line} reaches {model.text(n)} through {rec.tag}." for line, n, _ in met]
        lands = _lands(model, {n for _, n, _ in met})
        found.append(
            finding(
                "rows-joined",
                *sorted({_use(model, rec, pins), lands}, key=_spot),
                problem=f"{' '.join(texts)} So the lines feed the output of {drives} when "
                f"{rec.tag} closes.",
                hint=f"put a contactor between the output of {drives} and the point that "
                f"{rec.tag} feeds",
            )
        )
    return found


def _always(side: Side) -> bool:
    """Say whether *side* is a fuse, a breaker or an overload that no person uses as a switch."""
    return side.carries and not side.by_hand


def _open_poles(model: Model, pins: set[int]) -> list[Pole]:
    """Return the poles whose load pins are in *pins*. A pole with one point on both sides is left out.

    Such a pole is a `bypassed` finding.
    """
    at = model.point_of
    poles = [(a, b) for a, b in model.collected.poles if b in pins and {a, b} <= at.keys()]
    return [(a, b) for a, b in poles if at[a] != at[b]]


def _pins(model: Model, rec: DeviceRec, kind: type[Part]) -> set[int]:
    """Return the pins of the parts of *rec* that are of *kind*."""
    parts = [part for part in rec.parts.values() if isinstance(part, kind)]
    return {model.collected.pin(rec, pin) for part in parts for pin in part.pin_names}


def _walk(model: Model, poles: list[tuple[int, int, Side]], pin: int) -> dict[int, Way]:
    """Return each point that *poles* join to *pin*, nearest first, with the poles on the way to it."""
    at = model.point_of
    ways: dict[int, Way] = {at[pin]: ()}
    walk = [at[pin]]
    for point in walk:
        for a, b, _ in poles:
            if at.get(a) == point and at.get(b, point) not in ways:
                ways[at[b]] = (*ways[point], (a, b))
                walk.append(at[b])
    return ways


def _lines(model: Model, ways: dict[int, Way]) -> dict[tuple[str, ...], tuple[str, Way]]:
    """Return the nearest line of each supply on the points of *ways*, with the way to it.

    The key is the names of the supply's rails. A neutral is no line.
    """
    lines: dict[tuple[str, ...], tuple[str, Way]] = {}
    for point, way in ways.items():
        for rail in [model.collected.nodes[n].rail for n in model.points[point].rails]:
            if rail is not None and rail.supply_names and not rail.neutral:
                lines.setdefault(rail.supply_names, (rail.name, way))
    return lines


def _lands(model: Model, pins: set[int]) -> Where:
    """Return the first place in the files that connects one of *pins*."""
    lands = [connection_at(c) for c in model.connections if pins & {c.a, c.b}]
    return min(lands, key=_spot)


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
