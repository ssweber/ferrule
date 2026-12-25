"""Checks that device types declare: rules flagged on parts, and each type's `check(view)`."""

from __future__ import annotations

from collections.abc import Iterator

from ferrule.findings import Finding, finding, site
from ferrule.hints import Code, Hint
from ferrule.parts import Through, pins_named, split_face
from ferrule.project import DeviceRec
from ferrule.resolve import Model
from ferrule.view import Circuit, device_views


def device_rules(model: Model) -> list[Finding]:
    """Return the findings of each device type's `check(view)` rule, device by device."""
    found: list[Finding] = []
    for rec, view in zip(model.project.devices, device_views(model), strict=True):
        if rec.check is not None:
            found += list(rec.check(view))
    return found


def blocks_on(rec: DeviceRec, face: str) -> list[DeviceRec]:
    """Return the contact blocks on the socket *face* of *rec*, each on the back of the one before."""
    found: list[DeviceRec] = []
    block = rec.partner(face)
    while block is not None and block.parts_on_host:
        found.append(block)
        block = next((each for each in block.mounted if each.parts_on_host), None)
    return found


def stack_depth(model: Model) -> list[Finding]:
    """Report each stack of contact blocks that is deeper than `Attach(stack=...)` allows."""
    found = []
    for rec in model.project.devices:
        for name, face in rec.attach.items():
            if face.stack is None or (count := len(blocks_on(rec, name))) <= face.stack:
                continue
            blocks = "block" if face.stack == 1 else "blocks"
            label = f"{rec.tag} has {count} contact blocks in one stack, and it takes {face.stack}"
            found.append(
                finding(
                    "stack-depth",
                    site(rec.where, label, f'"{rec.tag}"'),
                    hint=f"mount at most {face.stack} contact {blocks} on {rec.tag}",
                    level="warning",
                )
            )
    return found


def unguarded(model: Model) -> list[Finding]:
    """Report each part flagged `guards=` that is not in series with what it guards.

    A guard is in series when the guarded pins have power with every pole in
    place, and have none without the guard's poles. Its poles are its NC side
    if it has one, because that side opens when the guard trips. Guarded pins
    that have no power at all are left alone. A guard such as `top:coil`
    names a part of the device mounted on the face `top`. Such a guard that
    names a pin by the label that the other type prints, where the other
    device's `labels` renamed the pin, is `mount-misfit`, as such an end of
    a jumper is. A guard on an empty face, or that names nothing else on
    the other device, guards nothing.
    """
    found: list[Finding] = []
    for rec, name, part, target in _guards(model):
        if target is not None:
            found.append(_unguarded(model, rec, name, part, *target))
            continue
        assert part.guards is not None
        face, key = split_face(part.guards, rec.attach)
        other = None if face is None else rec.partner(face)
        if face is not None and other is not None and key in other.unprinted:
            found.append(_misfit(rec, name, face, other, key))
    return found


def open_guards(model: Model) -> set[tuple[int, str]]:
    """Return each part flagged `guards=` that `unguarded` reports as not in series.

    Each entry is the id of the device's record and the name of the part.
    """
    return {(id(rec), name) for rec, name, _, target in _guards(model) if target is not None}


def _guards(
    model: Model,
) -> Iterator[tuple[DeviceRec, str, Through, tuple[DeviceRec, str] | None]]:
    """Yield each guard that is not in series with what it guards, with the host and the name of that.

    The host and the name are None for a guard whose `guards=` names
    nothing on the other device.
    """
    col = model.collected
    circuit = Circuit.of(model)
    for index, rec in enumerate(model.project.devices):
        for name, part in rec.parts.items():
            if part.guards is None or not isinstance(part, Through):
                continue
            target = _guarded(rec, part.guards)
            if target is None:
                yield rec, name, part, None
                continue
            host, key, pins = target
            points = [model.point_of.get(col.pin(host, pin)) for pin in pins]
            if any(p is None for p in points):
                continue
            ends = {p for p in points if p is not None}
            if not circuit.powered(ends):
                continue
            if circuit.powered(ends, {(index, name, bool(part.nc))}):
                yield rec, name, part, (host, key)


def _misfit(rec: DeviceRec, name: str, face: str, other: DeviceRec, key: str) -> Finding:
    """Return the `mount-misfit` error for a guard of *rec* that names a label of *other*.

    The type of *other*, the device on the face *face*, prints *key* on a
    pin that the device's `labels` renamed, so no pin of it prints *key*.
    """
    return finding(
        "mount-misfit",
        rec.faces[face].request.site(
            f"{other.called} has no pin {key} for {rec.part_text(name)} to guard"
        ),
        hint=f"mount {rec.called} on a device with a pin {key}",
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
    contact = Code("~" if part.nc else "", rec.part_code(name))
    end = f"{key} of {host.tag}" if guarded is None else host.part_code(key)
    row = Code("with wire(..., ", contact, f"): {verb}(", end, ")")
    return finding(
        "guard-not-in-series",
        site(where, f"{guard} is not in series with {target}"),
        hint=Hint("put ", contact, " in series with ", end, *((": ", row) if verb else ())),
        level="warning",
    )


def _guarded(rec: DeviceRec, path: str) -> tuple[DeviceRec, str, list[str]] | None:
    """Return the device, the name and the pins that *path* names from *rec*, such as `top:coil`.

    The name is read the way `.pin()` reads one. A name such as `top:coil`
    names a pin of the type of the device on the face `top`, so a pin that
    that device's `labels` renamed is read by its new label. Return None
    when the device has nothing by that name, or when the face is empty.
    """
    owner: DeviceRec | None = rec
    face, key = split_face(path, rec.attach)
    if face is not None:
        owner = rec.partner(face)
        if owner is not None:
            # A stand-in changes only its labels, so a renamed pin is the same screw.
            key = owner.relabeled.get(key, key)
    if owner is None:
        return None
    pins = pins_named(owner.parts, owner.pins, key)
    return (owner, key, pins) if pins else None
