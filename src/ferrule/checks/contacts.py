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
    """
    col = model.collected
    named = {(id(el.device), el.part) for el in [*col.uses, *col.endpoints] if el.part}
    landed = {col.pin(decl.device, name) for decl in model.project.pin_decls for name in decl.pins}
    covered = landed | set(model.unused) | model.unresolved
    found: list[Finding] = []
    for rec in model.project.devices:
        loads = [name for name, part in rec.parts.items() if part.role == "Load"]
        in_rows = [name for name in loads if (id(rec), name) in named]
        if not in_rows:
            continue
        load_pins = {pin for name in loads for pin in rec.parts[name].pin_names}
        switching = [name for name, part in rec.parts.items() if isinstance(part, Through)]
        if not switching:
            continue
        if any(
            (id(rec), name) in named
            or any(
                col.pin(rec, pin) in covered
                for pin in rec.parts[name].pin_names
                if pin not in load_pins
            )
            for name in switching
        ):
            continue
        found.append(_unused(rec, in_rows, switching))
    return found


def _unused(rec: DeviceRec, loads: list[str], parts: list[str]) -> Finding:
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
