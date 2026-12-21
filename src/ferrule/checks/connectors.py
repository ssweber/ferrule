"""The checks of a sensor's connector and the cordset on it.

A device with a connector has a plug face whose pins have numbers, such as
a `Sensor` with `connector=M8_3`. The pieces mounted on it, from the
device outward, are its chain: an `Extension` has a numbered socket and a
numbered plug, and a `Cordset` has a numbered socket and flying leads. The
checks walk each chain from the device:

- `cordset-missing` warns when no piece with flying leads ends the chain.
  The rows then land on the device's own pins, as on a pigtail.
- `connector-mismatch` reports each joint whose two pieces name different
  connectors.
- `cordset-pin` reports each wire that lands on a pin of the device or of
  an extension, because no lead of the cordset carries that pin. In a
  chain that ends in a host, such as a field box, the host's port lacks
  the pin.

`cable-open` reports a pre-made cable that a `.mount()` call joins at one
end only, such as a ZIPLink cable on its module with no card.
The pins of its open end are not `unconnected-pin` too, because a
row can't name them. An extension whose far end waits for a cordset is
`cordset-missing` alone.

`cable-crowded` reports a place of a host where the flying leads of two
pre-made cables plug in, such as two home runs on one bank of a field box.
"""

from __future__ import annotations

from ferrule.findings import Finding, Where, finding, site
from ferrule.mount import Pair
from ferrule.parts import Attach
from ferrule.project import DeviceRec
from ferrule.resolve import Model


def _faces(rec: DeviceRec, *, plug: bool) -> list[tuple[str, Attach]]:
    """Return the connector faces of *rec* whose pins have numbers, the plugs or else the sockets."""
    return [
        (name, face)
        for name, face in rec.attach.items()
        if face.kind == "connector" and face.numbers is not None and face.plug == plug
    ]


def _connector(rec: DeviceRec) -> object:
    """Return the value of option `connector` of *rec*, such as `M12_4`."""
    return rec.options.get("connector")


def open_faces(rec: DeviceRec) -> list[str]:
    """Return the faces of the pre-made cable *rec* that nothing is mounted on, when one is.

    A cable that no `.mount()` call joins at all has no open face here,
    because nothing uses it.
    """
    if not rec.premade or not rec.faces:
        return []
    return [face for face in rec.attach if rec.partner(face) is None]


def _waits_for_cordset(rec: DeviceRec, face: str) -> bool:
    """Say whether *face* of *rec* is the plug end of a sensor's chain, which `cordset-missing` covers."""
    attach = rec.attach[face]
    return attach.kind == "connector" and attach.plug


def cable_open(model: Model) -> list[Finding]:
    """Report each pre-made cable that a `.mount()` call joins at one end only.

    A cable with no plug face, such as a `FieldBox`, has its cores loose at
    the far end. Each of its faces is a port, and an empty port is normal:
    the cores under it are spare.
    """
    found: list[Finding] = []
    for rec in model.project.devices:
        if not any(face.plug for face in rec.attach.values()):
            continue
        faces = [f for f in open_faces(rec) if not _waits_for_cordset(rec, f)]
        if not faces:
            continue
        pair = next(iter(rec.faces.values()))
        # One face is "its card end", and several are "its ends a, b and c".
        listed = ", ".join(faces[:-1]) + f" and {faces[-1]}" if len(faces) > 1 else ""
        ends = f"ends {listed}" if listed else f"{faces[0]} end"
        found.append(
            finding(
                "cable-open",
                pair.request.site(f"{rec.called} has nothing mounted on its {ends}"),
                hint=f"mount the device for its {ends} with .mount(), or remove the cable. "
                "Until both ends are mounted, the build doesn't check the pins that the cable "
                "joins, such as a card's unwired pins",
            )
        )
    return found


def cable_crowded(model: Model) -> list[Finding]:
    """Report each place where two flying leads plug in (`Model.crowded`).

    The build can't pick which lead a wire there takes, so it lands the
    wire on neither and leaves it on the place. One finding covers every
    place that the same two or more cables crowd. A cable with two leads
    at one place has a finding for each such place.
    """
    col = model.collected
    places: dict[tuple[int, ...], list[str]] = {}
    cables: dict[tuple[int, ...], list[DeviceRec]] = {}
    found: list[Finding] = []
    for place, leads in model.crowded:
        recs = list({id(r): r for lead in leads if (r := col.nodes[lead].device)}.values())
        if len(recs) == 1:
            found += _two_leads(model, recs[0], place, leads)
            continue
        key = tuple(sorted(id(rec) for rec in recs))
        cables.setdefault(key, recs)
        places.setdefault(key, []).append(" and ".join(model.text(lead) for lead in leads))
    for key, recs in cables.items():
        # The request of the cable that mounts last in the file gets the caret.
        pairs = [pair for rec in recs for pair in rec.faces.values() if pair.plug is rec]
        if not pairs:
            continue
        last = max(pairs, key=lambda pair: _spot(pair.request.at))
        socket = last.socket.called
        named = " and ".join(rec.called for rec in recs)
        count = len(places[key])
        where = "one place" if count == 1 else f"{count} places"
        label = f"{named} both have a lead at {where} of {socket}, such as {places[key][0]}"
        found.append(
            finding(
                "cable-crowded",
                last.request.site(label),
                hint=f"plug one cable into each terminal or bank of {socket}. A wire there "
                "could land on either lead, so the build lands it on neither",
            )
        )
    return found


def _two_leads(model: Model, rec: DeviceRec, place: int, leads: tuple[int, ...]) -> list[Finding]:
    """Return the error for the leads *leads* of the one cable *rec* at *place*."""
    pairs = [pair for pair in rec.faces.values() if pair.plug is rec]
    if not pairs:
        return []
    names = " and ".join(str(model.collected.nodes[lead].pin) for lead in leads)
    label = f"{rec.called} has two leads at {model.text(place)}: {names}"
    return [
        finding(
            "cable-crowded",
            pairs[0].request.site(label),
            hint=f"give each lead of {rec.type} a terminal or bank of its own in the face's "
            f"numbers. The build can't pick which of {names} a wire there takes",
        )
    ]


def _spot(at: Where) -> tuple[str, int, int]:
    """Return the key that sorts *at* by its place in the file."""
    return (at.file, at.line, at.col)


def connectors(model: Model) -> list[Finding]:
    """Report a connector with no cordset, two connectors that differ, and a pin with no lead."""
    found: list[Finding] = []
    for rec in model.project.devices:
        plugs = _faces(rec, plug=True)
        if not plugs or _faces(rec, plug=False):
            # Only the device at the head of a chain starts one, such as a sensor.
            continue
        if id(rec) in model.collected.unmounted:
            # A mistake in its .mount() has a finding that covers the device.
            continue
        chain = [rec]
        here, face = rec, plugs[0][0]
        end: DeviceRec | None = None
        mismatch = False
        while (pair := here.faces.get(face)) is not None and pair.plug is here:
            there = pair.socket
            if _connector(here) != _connector(there):
                mismatch = True
                found.append(_mismatch(pair))
            chain.append(there)
            onward = _faces(there, plug=True)
            if not onward:
                end = there
                break
            here, face = there, onward[0][0]
        if end is None:
            found.append(_missing(rec, chain))
        elif not mismatch:
            found += _no_lead(model, chain)
    return found


def _missing(rec: DeviceRec, chain: list[DeviceRec]) -> Finding:
    """Return the warning for *rec*, whose *chain* ends with no piece that has flying leads."""
    connector = _connector(rec)
    if len(chain) == 1:
        label = f"{rec.tag} has connector {connector}, and no cordset is mounted on it"
    else:
        label = f"{rec.tag} ends in {chain[-1].called}, which has no flying leads"
    return finding(
        "cordset-missing",
        site(rec.where, label, f'"{rec.tag}"'),
        hint=f"mount a Cordset for {connector} at the end with .mount(), or leave connector= "
        "out for a sensor with a pigtail",
        level="warning",
    )


def _mismatch(pair: Pair) -> Finding:
    """Return the error for the joint *pair*, whose two pieces name different connectors."""
    plug, socket = pair.plug, pair.socket
    label = (
        f"{plug.called} has connector {_connector(plug)}, and {socket.called} takes "
        f"{_connector(socket)}"
    )
    return finding(
        "connector-mismatch",
        pair.request.site(label),
        hint=f"mount a piece for {_connector(plug)}, or correct connector= on one of them",
    )


def _no_lead(model: Model, chain: list[DeviceRec]) -> list[Finding]:
    """Return an error for each pin of *chain*, before its cordset, that a wire lands on."""
    col = model.collected
    inside = {id(rec) for rec in chain[:-1]}
    head, end = chain[0], chain[-1]
    found: list[Finding] = []
    seen: set[int] = set()
    for wire in model.wires:
        c = wire.connection
        for node in (c.a, c.b):
            made = col.nodes[node]
            rec, pin = made.device, made.pin
            if rec is None or pin is None or id(rec) not in inside or node in seen:
                continue
            seen.add(node)
            number = _number(rec, pin)
            if number is None:
                label = f"{model.text(node)} has no pin on the {_connector(head)} connector"
                hint = f"use a sensor whose connector has a pin for {pin}, or leave {pin} unused"
            else:
                # A wire on a pin of an extension carries the sensor's lead with that number.
                lead = pin if rec is head else _lead(head, number) or pin
                text = model.text(node) if rec is head else f"{head.tag}:{lead}"
                if end.premade:
                    label = f"{text} needs a lead on pin {number}, and {end.called} has none"
                    hint = f"mount a cordset with a lead on pin {number}, or leave {lead} unused"
                else:
                    # The chain ends in a host, such as a field box whose port lacks the pin.
                    label = f"{text} needs pin {number}, and its port on {end.called} has none"
                    hint = (
                        f"plug {head.tag} into a port that carries pin {number}, such as on a box "
                        f"with two signals per port, or leave {lead} unused"
                    )
            found.append(finding("cordset-pin", site(c.where, label), hint=hint))
    return found


def _number(rec: DeviceRec, pin: str) -> str | None:
    """Return the connector pin number of *pin* on *rec*, or None when no face numbers it."""
    for _, face in _faces(rec, plug=True):
        assert face.numbers is not None
        if pin in face.pins:
            return face.numbers[face.pins.index(pin)]
    return None


def _lead(rec: DeviceRec, number: str) -> str | None:
    """Return the pin of *rec* on connector pin *number*, or None when no face numbers it."""
    for _, face in _faces(rec, plug=True):
        assert face.numbers is not None
        if number in face.numbers:
            return face.pins[face.numbers.index(number)]
    return None
