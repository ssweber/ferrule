"""Read which pins and which device each pre-made cable is mounted between."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ferrule.ids import NodeId, PinId
    from ferrule.project import DeviceRec
    from ferrule.resolve import Model


def chain(rec: DeviceRec, name: str, cords: list[tuple[DeviceRec, str]]) -> tuple[DeviceRec, str]:
    """Add to *cords* each pre-made cable under pin *name* of *rec*, and return where the chain ends.

    Each entry is the cable and its pin that the chain passes. The chain
    ends at the first socket that is no pre-made cable, or at the last
    cable's pin when no socket holds it.
    """
    at, pin, seen = rec, name, {id(rec)}
    while (seat := at.seats.get(pin)) is not None and id(seat[0]) not in seen:
        socket, under = seat
        if not socket.premade:
            return socket, under
        cords.append(seat)
        at, pin = seat
        seen.add(id(socket))
    return at, pin


def land(model: Model, rec: DeviceRec, pin: str) -> NodeId:
    """Return the id of pin *pin* of *rec*, as the wire list prints it."""
    return model.id(model.collected.pin(rec, pin))


class Mounted:
    """The device that each pre-made cable is mounted on, and the pins that its leads are drawn at.

    A page draws a cordset at its sensor, with no tag of its own. So a
    lead such as CB:BK is drawn at the sensor's pin, such as PX1:BK.

    `users` maps the id of each cable's record to the device whose pins go
    through it. `flying` holds the id of each such record whose chain ends
    in flying leads. `lands` maps each pin whose cables end in a device or
    a strip to the place where a wire to the pin ends. `leads` maps each
    pin of a cable whose chain ends in flying leads to the pin of the
    device that it is drawn at, and `sensors` maps it to that device. A
    field box has a sensor on each port. `users` has the first of them, and
    `sensors` the first that is on the core.
    """

    def __init__(self, model: Model) -> None:
        self.users: dict[int, DeviceRec] = {}
        self.flying: set[int] = set()
        self.lands: dict[NodeId, NodeId] = {}
        self.leads: dict[NodeId, PinId] = {}
        self.sensors: dict[NodeId, DeviceRec] = {}
        for rec in sorted(model.project.devices, key=lambda each: each.order()):
            for name in rec.pins:
                cords: list[tuple[DeviceRec, str]] = []
                end, pin = chain(rec, name, cords)
                if not cords:
                    continue
                if not end.premade:
                    self.lands[rec.pin_id(name)] = land(model, end, pin)
                if rec.premade:
                    continue
                for cord, under in cords:
                    self.users.setdefault(id(cord), rec)
                    if end.premade:
                        self.flying.add(id(cord))
                        core = land(model, cord, under)
                        self.leads.setdefault(core, rec.pin_id(name))
                        self.sensors.setdefault(core, rec)
