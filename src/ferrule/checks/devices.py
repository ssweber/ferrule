"""Checks that device types declare: rules flagged on parts, and each type's `check(view)`."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from ferrule.checks.trips import Coil, Trips
from ferrule.findings import Finding, Where, finding, site
from ferrule.hints import Code, Hint, py_name, spread
from ferrule.parts import Through, pins_named, split_face
from ferrule.project import DeviceRec, name_order
from ferrule.resolve import Model
from ferrule.view import device_views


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
    """Report each part flagged `guards=` that leaves on what it must stop when it trips.

    A guard stops the guarded pins when they have power with every pole in
    place, and have none once the guard has tripped (`Trips.opened`).
    Guarded pins that have no power at all are left alone.

    The trip contact of an overload must also stop each other contactor that
    feeds a load through the overload, such as the second one of a reversing
    pair (`Trips.left_on`). One contactor on each way is enough. So when a
    main contactor drops, the pair after it can stay on. An overload gets one
    finding, which names every contactor that stays on. When the trip contact
    has no wire and the overload is mounted on no contactor, `contacts-unused`
    is the finding.

    A guard such as `top:coil` names a part of the device mounted on the
    face `top`. Such a guard that names a pin by the label that the other
    type prints, where the other device's `labels` renamed the pin, is
    `mount-misfit`, as such an end of a jumper is. A guard that names nothing
    else on the other device guards nothing.
    """
    found: list[Finding] = []
    for guard in _guards(model):
        rec, name, part, own = guard.rec, guard.name, guard.part, guard.own
        if guard.left:
            found.append(_unguarded(model, guard))
        assert part.guards is not None
        face, key = split_face(part.guards, rec.attach)
        other = None if face is None else rec.partner(face)
        if own is None and face is not None and other is not None and key in other.unprinted:
            found.append(_misfit(rec, name, face, other, key))
    return found


def open_guards(model: Model) -> set[tuple[int, str]]:
    """Return each part flagged `guards=` that `unguarded` reports as not in series.

    Each entry is the id of the device's record and the name of the part.
    """
    return {(id(guard.rec), guard.name) for guard in _guards(model) if guard.left}


@dataclass(frozen=True)
class _Guard:
    """The part *name* of *rec*, which has `guards=`.

    `own` is what its `guards=` names, or None when that is nothing. `left`
    lists what stays on when it trips. `stops` adds the coil of each other
    contactor that it must stop. Both lists are in the order of the names.
    """

    rec: DeviceRec
    name: str
    part: Through
    own: Coil | None
    left: list[Coil]
    stops: list[Coil]


def _guards(model: Model) -> Iterator[_Guard]:
    """Yield each part flagged `guards=`, with what stays on when it trips."""
    parts = [(rec, *item) for rec in model.project.devices for item in rec.parts.items()]
    guards = [(rec, n, p) for rec, n, p in parts if p.guards is not None and isinstance(p, Through)]
    trips = Trips(model) if guards else None
    for rec, name, part in guards:
        assert part.guards is not None and trips is not None
        host, key, pins = _guarded(rec, part.guards) or (None, "", [])
        own = None if host is None else (host, key)
        opened = trips.opened(rec, name, bool(part.nc))
        # A trip only opens contacts, so a part that has power after it had power before it.
        ends = {model.point_of.get(model.collected.pin(host, pin)) for pin in pins if host}
        on = own if ends <= trips.circuit.reached(opened) else None
        wired = any(model.collected.pin(rec, pin) in model.wired for pin in part.pin_names)
        left = trips.left_on(rec, opened, on) if on or wired else set[Coil]()
        stops = left | (trips.coils_on(rec) or set())
        yield _Guard(rec, name, part, own, sorted(left, key=_order), sorted(stops, key=_order))


def _order(coil: Coil) -> tuple[object, object]:
    return name_order(coil[0].tag), name_order(coil[1])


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


def _unguarded(model: Model, guard: _Guard) -> Finding:
    """Return the finding for *guard*, which leaves on something that it must stop.

    With a contactor other than the one that its `guards=` names, the finding
    points at the row of each coil too.
    """
    rec, left = guard.rec, guard.left
    nc = "~" if guard.part.nc else ""
    contact = Code(nc, rec.part_code(guard.name))
    problem = f"{contact} is not in series with {spread([_end(x) for x in left], last=' or ')}"
    where = _use(model, rec, guard.name, bool(guard.part.nc))
    put, to = ("move ", " to") if where else ("put ", " in")
    # A row may use the other side of the contact by mistake.
    where = where or _use(model, rec, guard.name) or rec.where
    sites = [site(where, problem)]
    if left != [guard.own]:
        sites = [site(where), *(site(_use(model, *each) or each[0].where) for each in left)]
        tags = " or ".join(dict.fromkeys(py_name(host.tag) for host, _ in left))
        problem += f". A trip of {py_name(rec.tag)} would not stop {tags}."
    host, key = left[0]
    role = host.parts[key].role if key in host.parts else None
    verb = {"Load": "load", "Transform": "load", "Input": "sense"}.get(role)
    if len(guard.stops) > 1:
        # A second row with the contact would be a `contact-twice` error.
        shared = spread([_end(x) for x in guard.stops], last=" and ")
        place = " share: ahead of their rows, or in their common return"
        hint = Hint(put, contact, f"{to} a place that ", shared, place)
    else:
        row = Hint(": ", Code("with wire(..., ", contact, f"): {verb}(", _end(left[0]), ")"))
        hint = Hint("put ", contact, " in series with ", _end(left[0]), row if verb else "")
    text = "" if sites[0].label else problem
    return finding("guard-not-in-series", *sites, problem=text, hint=hint, level="warning")


def _end(at: Coil) -> str | Code:
    host, key = at
    return host.part_code(key) if key in host.parts else f"{key} of {host.tag}"


def _use(model: Model, rec: DeviceRec, name: str, nc: bool | None = None) -> Where | None:
    """Return the first place where a row names part *name* of *rec*, or only its NO or NC side by *nc*."""
    rows = [*model.collected.uses, *model.collected.endpoints]
    parts = [el for el in rows if el.device is rec and el.part == name]
    places = [el.where for el in parts if nc is None or el.nc == nc]
    return min(places, key=lambda x: (x.file, x.line, x.col), default=None)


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
