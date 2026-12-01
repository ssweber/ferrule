"""Checks on pins and devices: unconnected pins, unused declarations, and supplied links."""

from __future__ import annotations

from ferrule.checks._common import finding
from ferrule.connect import is_starter
from ferrule.findings import Finding
from ferrule.project import DeviceRec, py_name
from ferrule.resolve import Model


def device_unused(model: Model) -> list[Finding]:
    """Report each device that nothing uses and no `.unused()` names."""
    return [
        finding(
            "device-unused",
            rec.where,
            f"{rec.tag} is declared, and no row, .pin() or cable uses it.",
            f"Use it in a row, or declare {py_name(rec.tag)}.unused() if it is fitted and not wired.",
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
                found.append(
                    finding(
                        "unused-connected",
                        decl.where,
                        f"{py_name(rec.tag)}.unused(...) says {rec.tag}:{name} is left "
                        "unconnected, and it is connected.",
                        f"Remove {name} from .unused(), or remove its connection.",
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
        fix = (
            f'Connect it with a cable: Cable("name", ends=({device}.{port}, ...)), '
            f'or declare {device}.unused("{name}") if nothing plugs into it.'
        )
    elif pin.function == "Earth":
        fix = f"Connect it: {device}.pin(Earth, PE). An earth pin can't be left unused."
    elif pin.function:
        fix = (
            f"Connect it in a row, or declare it: {device}.pin({pin.function}, point), "
            f'or {device}.unused("{name}") if it stays unwired.'
        )
    else:
        fix = (
            f'Connect it in a row, or declare it: {device}.pin("{name}", point), '
            f'or {device}.unused("{name}") if it stays unwired.'
        )
    return finding("unconnected-pin", rec.where, f"{rec.tag}:{name}{what} is unconnected.", fix)


def link_left_out(model: Model) -> list[Finding]:
    """Suggest leaving out each supplied link that a jumpered `.pin()` does not use."""
    return [
        finding(
            "link-left-out",
            link.decl.where,
            f"The build leaves out the supplied link {link.pins[0]}-{link.pins[1]} on "
            f"{link.device}, because {link.pins[0]} and {link.pins[1]} are not jumpered together.",
            "Leave that link out when you fit the jumpers. If the two pins belong together, "
            "list both in one jumpered .pin().",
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
                f"{text} is already used in the row at {earlier.where}, and a part of a device "
                "can be in one row only.",
                f"Use another part, or name the point after {text} in the first row with "
                "`as NAME` and start this row from it with power(NAME).",
            )
        )
    return found


def fitted_location(model: Model) -> list[Finding]:
    """Report each fitted device declared in another location than its host."""
    return [
        finding(
            "fitted-location",
            rec.where,
            f"{rec.tag} is fitted to {rec.host.tag}, which is mounted in "
            f"{rec.host.location.name}, and {rec.tag} is declared in {rec.location.name}.",
            f"Declare {rec.tag} in the same Location block as {rec.host.tag}.",
        )
        for rec in model.project.devices
        if rec.host is not None and rec.location is not rec.host.location
    ]


def single_phase(model: Model) -> list[Finding]:
    """Report `single_phase=True` on a device with no three-pole overload fitted to it."""
    return [
        finding(
            "single-phase",
            rec.where,
            f"{rec.tag} is declared single_phase=True, and no three-pole overload is fitted "
            "to it, so the build has nowhere to put the jumper.",
            "Fit its overload with fitted=[...], or remove single_phase=True.",
        )
        for rec in model.project.devices
        if rec.options.get("single_phase") and not is_starter(rec)
    ]


def _checked(model: Model, rec: DeviceRec) -> bool:
    """Say whether something uses *rec*, or an `.unused()` names it, so its pins are checked."""
    return id(rec) in model.collected.used or any(
        d.device is rec for d in model.project.unused_decls
    )
