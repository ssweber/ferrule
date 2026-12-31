"""Rules that a device type's `check(view)` method can call, for types that share a pattern.

A type that ferrule ships calls one, and a type in a shop's own file can
call the same one. Each rule reads only the view, and returns findings.
"""

from __future__ import annotations

from ferrule.findings import Finding, finding, site
from ferrule.view import DeviceView

# What a file that writes its own device type imports from this module.
__all__ = ["check_interlock"]


def check_interlock(view: DeviceView) -> list[Finding]:
    """Return a warning for each coil of a host of *view* that no NC contact of another host breaks.

    *view* is a device mounted on two hosts or more, such as a mechanical
    interlock that clips between two contactors. It stops the hosts from
    closing together. The drawing must stop that electrically as well, so
    the coil circuit of each host needs an NC contact of every other host in
    series. The coil is the host's default Load part, the part that
    `load(C1)` means. An NC contact on a block mounted on a host counts as
    the host's own. A contact that the coil of its host doesn't move, such as
    a trip contact, doesn't count. The rule skips a coil that has no power at
    all, and a device with fewer than two hosts.
    """
    found: list[Finding] = []
    hosts = view.hosts
    if len(hosts) < 2:
        return found
    for host in hosts:
        for other in hosts:
            if other is host:
                continue
            _, unbroken = coils(host, other)
            found += [_unbroken(host, name, other) for name in unbroken]
    return found


def coils(host: DeviceView, other: DeviceView) -> tuple[list[str], list[str]]:
    """Return the default Load parts of *host* that have power, and which of them *other* can't cut.

    *other* can't cut a part that still has power when every NC contact that
    the coil of *other* moves is open. A trip contact stays closed while
    *other* is on, so it cuts nothing.
    """
    opened = [(device, name) for device, name in _ncs(other) if device.opens_with_coil(name)]
    powered = [
        name
        for name, part in host.parts.items()
        if part.role == "Load" and part.default and host.powered(name)
    ]
    return powered, [name for name in powered if host.powered(name, opened)]


def moved_note(*others: DeviceView) -> str:
    """Return the end of a hint for a missing NC contact of *others*, when one that they have doesn't count."""
    counts = [device.opens_with_coil(name) for other in others for device, name in _ncs(other)]
    return "" if all(counts) else ". Only a contact that the coil moves counts"


def _unbroken(host: DeviceView, name: str, other: DeviceView) -> Finding:
    coil = f"{host.name}.{name}"
    uses = [use for use in host.uses if use.part == name]
    where = uses[0].where if uses else host.where
    return finding(
        "interlock-not-in-series",
        site(where, f"no NC contact of {other.tag} is in series with {coil}"),
        hint=f"put an NC contact of {other.tag} in series with the coil of {host.tag}"
        f"{moved_note(other)}",
        level="warning",
    )


def _ncs(device: DeviceView) -> list[tuple[DeviceView, str]]:
    """Return each part with an NC side on *device* and on the blocks mounted on it."""
    return [(on, name) for on in _stack(device) for name, part in on.parts.items() if part.nc]


def _stack(device: DeviceView) -> list[DeviceView]:
    """Return *device* and the blocks mounted on it, and on those blocks, in the order of faces."""
    out = [device]
    for mounted in device.mounted:
        if mounted.parts_on_host:
            out += _stack(mounted)
    return out
