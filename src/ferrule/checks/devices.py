"""Checks that device types declare: rules flagged on parts, and each type's `check(view)`."""

from __future__ import annotations

from ferrule.findings import Finding, finding, site
from ferrule.parts import HOST, Through, pins_named
from ferrule.project import DeviceRec, py_name
from ferrule.resolve import Model
from ferrule.view import Circuit, device_views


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
    that have no power at all are left alone. A `host:` guard that names a
    pin by the label that the host's type prints, where the host's `labels`
    renamed the pin, is `fitted-misfit`, as a `host:` end of a jumper is. A
    `host:` guard that names nothing else on the host guards nothing.
    """
    col = model.collected
    circuit = Circuit.of(model)
    found: list[Finding] = []
    for index, rec in enumerate(model.project.devices):
        for name, part in rec.parts.items():
            if part.guards is None or not isinstance(part, Through):
                continue
            target = _guarded(rec, part.guards)
            if target is None:
                key = part.guards[len(HOST) :]
                if part.guards.startswith(HOST) and rec.host and key in rec.host.unprinted:
                    found.append(_misfit(rec, name, rec.host, key))
                continue
            host, key, pins = target
            points = [model.point_of.get(col.pin(host, pin)) for pin in pins]
            if any(p is None for p in points):
                continue
            ends = {p for p in points if p is not None}
            if not circuit.powered(ends):
                continue
            if not circuit.powered(ends, {(index, name, bool(part.nc))}):
                continue
            found.append(_unguarded(model, rec, name, part, host, key))
    return found


def _misfit(rec: DeviceRec, name: str, host: DeviceRec, key: str) -> Finding:
    """Return the `fitted-misfit` error for a `host:` guard of *rec* that names a label of *host*.

    The host's type prints *key* on a pin that the host's `labels` renamed,
    so no pin of the host prints it.
    """
    return finding(
        "fitted-misfit",
        site(
            host.where,
            f"{host.tag} has no pin {key} for {rec.part_text(name)} to guard",
            py_name(rec.tag),
        ),
        hint=f"remove {rec.tag} from fitted=, or fit it to a device with a pin {key}",
    )


def _unguarded(
    model: Model, rec: DeviceRec, name: str, part: Through, host: DeviceRec, key: str
) -> Finding:
    guard = ("~" if part.nc else "") + rec.part_text(name)
    guarded = host.parts.get(key)
    role = guarded.role if guarded is not None else None
    target = host.part_text(key) if guarded is not None else f"{key} of {host.tag}"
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

    The name is read the way `.pin()` reads one. A `host:` name names a pin
    of the host's type, so a pin that the host's `labels` renamed is read by
    its new label. Return None when the device has nothing by that name, or
    *path* names the host of a device that is fitted to no host or to more
    than one.
    """
    owner: DeviceRec | None = rec
    key = path
    if path.startswith(HOST):
        owner, key = rec.host, path[len(HOST) :]
        if owner is not None:
            # A stand-in host changes only its labels, so a renamed pin is the same screw.
            key = owner.relabeled.get(key, key)
    if owner is None:
        return None
    pins = pins_named(owner.parts, owner.pins, key)
    return (owner, key, pins) if pins else None
