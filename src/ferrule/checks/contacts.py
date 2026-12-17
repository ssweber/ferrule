"""Checks on what a device's coil switches: a coil whose contacts are never used."""

from __future__ import annotations

from ferrule.checks._common import joined
from ferrule.findings import Finding, finding, site
from ferrule.parts import Through
from ferrule.project import DeviceRec, py_name
from ferrule.resolve import Model


def contacts_unused(model: Model) -> list[Finding]:
    """Report each device whose Load part is in a row while none of its switching parts is used.

    A switching part is a Through or Contact part. It counts as used when a
    row names it, by any name, or when a `.pin()` or an `.unused()` names one
    of its pins. A pin that the switching part shares with a Load part does
    not count. A `.pin()` on that pin may be meant for the Load, such as
    `.pin(Return, DC_0V)` on a coil common. A switching part also counts as
    used when another finding already reports one of its pins. The drawing
    then gets one finding for that mistake, not two. The check reads only
    the roles of the parts, never the device type.

    A device and the blocks mounted on it are checked as one, by the names
    that rows use for their parts: `M1.aux[2]` in a row is a used contact
    of M1. A block is checked with the device at the bottom of its stack.
    """
    col = model.collected
    rows = [*col.uses, *col.starts, *col.endpoints]
    named = {(id(el.device), el.part) for el in rows if el.part}
    landed = {col.pin(decl.device, name) for decl in model.project.pin_decls for name in decl.pins}
    covered = landed | set(model.unused) | model.unresolved
    found: list[Finding] = []
    for rec in model.project.devices:
        if rec.named_on is not None:
            continue
        parts = {name: rec.names.get(name, (rec, name)) for name in rec.names or rec.parts}
        roles = {name: owner.parts[key] for name, (owner, key) in parts.items()}
        loads = [name for name, part in roles.items() if part.role == "Load"]
        in_rows = [name for name in loads if (id(parts[name][0]), parts[name][1]) in named]
        if not in_rows:
            continue
        load_pins = {(id(parts[name][0]), pin) for name in loads for pin in roles[name].pin_names}
        switching = [name for name, part in roles.items() if isinstance(part, Through)]
        if not switching:
            continue
        if any(_used(model, parts[name], named, covered, load_pins) for name in switching):
            continue
        found.append(_unused(rec, in_rows, switching))
    return found


def _used(
    model: Model,
    at: tuple[DeviceRec, str],
    named: set[tuple[int, str]],
    covered: set[int],
    load_pins: set[tuple[int, str]],
) -> bool:
    """Return whether a row names the switching part *at*, or a declaration covers one of its pins."""
    owner, key = at
    if (id(owner), key) in named:
        return True
    pins = [pin for pin in owner.parts[key].pin_names if (id(owner), pin) not in load_pins]
    # A declaration on the screw under a relay's pin covers the pin too.
    return any(
        model.collected.pin(owner, pin) in covered
        or model.collected.pin(*owner.screw(pin)) in covered
        for pin in pins
    )


def _unused(rec: DeviceRec, loads: list[str], parts: list[str]) -> Finding:
    """Return the finding for *rec*, with its parts by the names that rows use."""
    device = py_name(rec.tag)
    load_texts = [f"{device}.{name}" for name in loads]
    texts = [f"{device}.{name}" for name in parts]
    keys = ", ".join(f'"{name}"' for name in parts)
    in_rows = "is in a row" if len(loads) == 1 else "are in rows"
    in_none = "is in none" if len(parts) == 1 else "are in none"
    label = f"{joined(load_texts)} {in_rows}, and {joined(texts)} {in_none}"
    if len(parts) == 1:
        hint = f"use {texts[0]} in a row, or declare {device}.unused({keys}) if it stays unwired"
    else:
        hint = f"use one of them in a row, or declare {device}.unused({keys}) if they stay unwired"
    return finding("contacts-unused", site(rec.where, label), hint=hint, level="warning")
