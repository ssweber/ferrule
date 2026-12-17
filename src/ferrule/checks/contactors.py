"""The check on contactors that feed the same point."""

from __future__ import annotations

from itertools import combinations

from ferrule.checks._common import joined
from ferrule.findings import Finding, Where, finding
from ferrule.resolve import Model, contactor_loads
from ferrule.rules import coils
from ferrule.view import device_views


def contactors_both_on(model: Model) -> list[Finding]:
    """Warn about each pair of contactors whose main poles feed the same point.

    The warning goes away when the coil circuit of each contactor has an NC
    contact of the other in series. A contactor with no coil, or with a coil
    that has no power, counts as lacking the contact. A pair that a mechanical
    interlock's rule already reports gets no second warning.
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
    contactors = sorted(
        contactor_loads(model.project, col), key=lambda c: (c[0].tag, _spot(c[0].where))
    )
    for (one, pins), (two, others) in combinations(contactors, 2):
        shared = {model.point_of.get(n) for n in pins} & {model.point_of.get(n) for n in others}
        if not shared - {None}:
            continue
        missing: list[str] = []
        warned = False
        for host, other in ((one, two), (two, one)):
            powered, unbroken = coils(view_of[id(host)], view_of[id(other)])
            warned = warned or bool(unbroken)
            if unbroken or not powered:
                missing.append(
                    f"an NC contact of {other.tag} in series with the coil of {host.tag}"
                )
        interlocked = any({id(one), id(two)} <= hosts for hosts in interlocks)
        if not missing or (warned and interlocked):
            continue
        uses = [
            min(
                [el.where for el, _, end in col.passes if end in mine] or [rec.where],
                key=_spot,
            )
            for rec, mine in ((one, pins), (two, others))
        ]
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


def _spot(where: Where) -> tuple[str, int, int]:
    return (where.file, where.line, where.col)
