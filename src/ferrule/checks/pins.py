"""Checks on pins and devices: unconnected pins, unused declarations, and supplied links."""

from __future__ import annotations

from ferrule.checks._common import what_at
from ferrule.connect import is_starter
from ferrule.findings import Finding, finding, site
from ferrule.project import DeviceRec, py_name
from ferrule.resolve import Model


def device_unused(model: Model) -> list[Finding]:
    """Report each device that nothing uses and no `.unused()` names."""
    return [
        finding(
            "device-unused",
            site(rec.where, "no row, .pin() or cable uses it"),
            hint=f"use it in a row, or declare {py_name(rec.tag)}.unused() if it is fitted "
            "and not wired",
        )
        for rec in model.project.devices
        if not _checked(model, rec)
    ]


def unused_connected(model: Model) -> list[Finding]:
    """Report each pin that `.unused()` names and a connection reaches."""
    found = []
    for rec in model.project.devices:
        if not _checked(model, rec):
            continue
        for name in rec.pins:
            node = model.collected.pin(rec, name)
            decl = model.unused.get(node)
            if decl is not None and node in model.connected:
                at, token = decl.places.get(name, (decl.where, f'"{name}"'))
                found.append(
                    finding(
                        "unused-connected",
                        site(at, f"{rec.tag}:{name} is connected", token),
                        hint=f"remove {name} from .unused(), or remove its connection",
                    )
                )
    return found


def unconnected_pins(model: Model) -> list[Finding]:
    """Report each pin that nothing connects and nothing declares spare or unused."""
    spares = set(model.spares)
    found = []
    for rec in model.project.devices:
        if not _checked(model, rec):
            continue
        for name in rec.pins:
            node = model.collected.pin(rec, name)
            if (
                node in model.connected
                or node in model.unresolved
                or node in model.unused
                or model.text(node) in spares
            ):
                continue
            found.append(_unconnected(rec, name))
    return found


def _unconnected(rec: DeviceRec, name: str) -> Finding:
    pin = rec.pins[name]
    device = py_name(rec.tag)
    what = f" ({pin.function})" if pin.function else ""
    port = next(
        (k for k, part in rec.parts.items() if part.role == "Port" and name in part.pin_names),
        None,
    )
    if port is not None:
        hint = (
            f'connect it with a cable, Cable("name", ends=({device}.{port}, ...)), '
            f'or declare {device}.unused("{name}") if nothing plugs into it'
        )
    elif pin.function == "Earth":
        hint = f"connect it with {device}.pin(Earth, PE); an earth pin can't be left unused"
    else:
        key = pin.function or f'"{name}"'
        hint = (
            f"connect it in a row, or declare {device}.pin({key}, point), "
            f'or {device}.unused("{name}") if it stays unwired'
        )
    return finding(
        "unconnected-pin", site(rec.where, f"{rec.tag}:{name}{what} is unconnected"), hint=hint
    )


def link_left_out(model: Model) -> list[Finding]:
    """Suggest leaving out each supplied link that a jumpered `.pin()` does not use."""
    return [
        finding(
            "link-left-out",
            site(
                what_at(link.decl),
                f"{link.pins[0]} and {link.pins[1]} are not jumpered together",
            ),
            hint=f"leave the supplied link {link.pins[0]}-{link.pins[1]} out when you fit "
            "the jumpers",
            level="hint",
        )
        for link in model.links
        if not link.fitted and link.decl is not None and not link.lost
    ]


def contact_twice(model: Model) -> list[Finding]:
    """Report each part of a device that a second row uses."""
    found = []
    first = {}
    for el in model.collected.uses:
        key = (id(el.device), el.part, el.nc)
        earlier = first.setdefault(key, el)
        if earlier is el:
            continue
        text = el.written or el.text
        found.append(
            finding(
                "contact-twice",
                el.where,
                earlier.where,
                problem=f"{text} is used in two rows, and a part can be in one row only.",
                hint=f"use another part, or name the point after {text} in the first row with "
                "`as NAME` and start this row from it with power(NAME)",
            )
        )
    return found


def fitted_location(model: Model) -> list[Finding]:
    """Report each fitted device declared in another location than its host."""
    return [
        finding(
            "fitted-location",
            site(rec.where, f"fitted to {rec.host.tag}, which is in {rec.host.location.name}"),
            hint=f"declare {rec.tag} in the same Location block as {rec.host.tag}",
        )
        for rec in model.project.devices
        if rec.host is not None and rec.location is not rec.host.location
    ]


def single_phase(model: Model) -> list[Finding]:
    """Report `single_phase=True` on a device with no three-pole overload fitted to it."""
    return [
        finding(
            "single-phase",
            site(rec.where, "no three-pole overload is fitted to take the jumper", "single_phase="),
            hint="fit its overload with fitted=[...], or remove single_phase=True",
        )
        for rec in model.project.devices
        if rec.options.get("single_phase") and not is_starter(rec)
    ]


def _checked(model: Model, rec: DeviceRec) -> bool:
    """Say whether something uses *rec*, or an `.unused()` names it, so its pins are checked."""
    return id(rec) in model.collected.used or any(
        d.device is rec for d in model.project.unused_decls
    )
