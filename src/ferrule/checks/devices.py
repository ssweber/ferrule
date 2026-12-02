"""Checks that device types declare: rules flagged on parts, and each type's `check(view)`."""

from __future__ import annotations

from collections import deque

from ferrule.findings import Finding, finding, site
from ferrule.parts import HOST, Through, pins_named
from ferrule.project import DeviceRec, py_name
from ferrule.resolve import Model
from ferrule.view import device_views


def device_rules(model: Model) -> list[Finding]:
    """Return the findings of each device type's `check(view)` rule, device by device."""
    found: list[Finding] = []
    for rec, view in zip(model.project.devices, device_views(model), strict=True):
        if rec.check is not None:
            found += list(rec.check(view))
    return found


def unguarded(model: Model) -> list[Finding]:
    """Report each part flagged `guards=` that is not in series with what it guards.

    A guard is in series when the guarded pins have power with every pole in
    place, and have none without the guard's poles. Its poles are its NC side
    if it has one, because that side opens when the guard trips. Guarded pins
    that have no power at all are left alone.
    """
    col = model.collected
    edges = _edges(model)
    sources = {p.index for p in model.points if p.sources}
    found: list[Finding] = []
    for rec in model.project.devices:
        for name, part in rec.parts.items():
            if part.guards is None or not isinstance(part, Through):
                continue
            target = _guarded(rec, part.guards)
            if target is None:
                continue
            host, key, pins = target
            points = [model.point_of.get(col.pin(host, pin)) for pin in pins]
            if any(p is None for p in points):
                continue
            ends = {p for p in points if p is not None}
            if not _powered(ends, edges, sources, set()):
                continue
            side = (id(rec), name, bool(part.nc))
            if not _powered(ends, edges, sources, {side}):
                continue
            found.append(_unguarded(model, rec, name, part, host, key))
    return found


def _unguarded(
    model: Model, rec: DeviceRec, name: str, part: Through, host: DeviceRec, key: str
) -> Finding:
    guard = ("~" if part.nc else "") + f"{py_name(rec.tag)}.{name}"
    guarded = host.parts.get(key)
    role = guarded.role if guarded is not None else None
    target = f"{py_name(host.tag)}.{key}" if guarded is not None else f"{key} of {host.tag}"
    uses = sorted(
        (el for el in model.collected.uses if el.device is rec and el.part == name),
        key=lambda el: (el.where.file, el.where.line, el.where.col),
    )
    where = uses[0].where if uses else rec.where
    verb = {"Load": "load", "Transform": "load", "Input": "sense"}.get(role)
    example = f": wire(..., {guard}): {verb}({target})" if verb else ""
    return finding(
        "guard-not-in-series",
        site(where, f"{guard} is not in series with {target}"),
        hint=f"put {guard} in series with {target}{example}",
        level="warning",
    )


def _guarded(rec: DeviceRec, path: str) -> tuple[DeviceRec, str, list[str]] | None:
    """Return the device, the name and the pins that *path* names from *rec*, such as `host:coil`.

    The name is read the way `.pin()` reads one. Return None when the device
    has nothing by that name, or *path* names the host of a device that is
    not fitted.
    """
    owner: DeviceRec | None = rec
    key = path
    if path.startswith(HOST):
        owner, key = rec.host, path[len(HOST) :]
    if owner is None:
        return None
    pins = pins_named(owner.parts, owner.pins, key)
    return (owner, key, pins) if pins else None


Edge = tuple[int, int, tuple[int, str, bool]]


def _edges(model: Model) -> list[Edge]:
    """Return a link between the points on the two sides of every pole, with the side it is on."""
    col = model.collected
    edges: list[Edge] = []
    for rec in model.project.devices:
        for name, part in rec.parts.items():
            if not isinstance(part, Through):
                continue
            for nc, poles in ((False, part.poles), (True, part.nc)):
                for a, b in poles:
                    pa = model.point_of.get(col.pin(rec, a.name))
                    pb = model.point_of.get(col.pin(rec, b.name))
                    if pa is not None and pb is not None and pa != pb:
                        edges.append((pa, pb, (id(rec), name, nc)))
    return edges


def _powered(
    ends: set[int], edges: list[Edge], sources: set[int], skip: set[tuple[int, str, bool]]
) -> bool:
    """Say whether a source reaches every point in *ends* through poles not in *skip*."""
    links: dict[int, list[int]] = {}
    for a, b, side in edges:
        if side not in skip:
            links.setdefault(a, []).append(b)
            links.setdefault(b, []).append(a)
    reached = set(sources)
    queue = deque(sources)
    while queue:
        for nxt in links.get(queue.popleft(), ()):
            if nxt not in reached:
                reached.add(nxt)
                queue.append(nxt)
    return ends <= reached
