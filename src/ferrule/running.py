"""Work out which coils have power in one situation, and where their contacts then stand.

A situation (`circuit.At`) says where each mover may stand. `Running.settle()`
moves each `Follower` until nothing changes.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, Mapping, Set
from dataclasses import dataclass
from functools import cache
from typing import TypeVar

from ferrule.circuit import At, Circuit, Pole
from ferrule.model import Model
from ferrule.movers import coil_of
from ferrule.parts import Contact, Input, Load, Part
from ferrule.project import DeviceRec, name_order

S = TypeVar("S")

Ask = tuple[DeviceRec, str]
"""A load or an input: its device, and the name of the part."""

OFF, ON = frozenset({0}), frozenset({1})
"""The positions of a mover without power and with it, after every delay (`movers.throw_of()`)."""


@dataclass(frozen=True)
class Follower:
    """Contacts that move together, and the loads and inputs that must all have power to hold them.

    `loads` has the coil that moves the contacts, or every load of the device when
    no coil does. The program of a PLC isn't in the drawing, so its outputs have
    no `inputs`. `off` is where the mover stands without power.
    """

    rec: DeviceRec
    mover: Hashable
    loads: tuple[Ask, ...]
    inputs: tuple[Ask, ...]
    off: frozenset[int]


class Unsettled(Exception):
    """Raised when the contacts of the devices that it names never come to rest."""


def settled(
    state: S, step: Callable[[S], S], stands: Callable[[S], At], tags: Mapping[Hashable, str]
) -> S:
    """Return the state in which *step* changes nothing, from *state* on.

    *stands* returns the situation of a state, and *tags* names the device of each mover that
    *step* moves. It raises `Unsettled` when the states come back in turn, or never end.
    """
    seen, most = list[S](), 500 + len(tags)
    while state not in seen and len(seen) < most:
        seen.append(state)
        state = step(state)
    # No chain of relays takes that many steps, and rings of relays can take millions.
    again = [stands(x) for x in seen[seen.index(state) if state in seen else most // 2 :]]
    if len(again) > 1:
        moved = {tag for x, tag in tags.items() if len({at.get(x) for at in again}) > 1}
        raise Unsettled("these devices never rest: " + ", ".join(sorted(moved, key=name_order)))
    return state


class Running:
    """The followers of a model, and the points that have power in a situation."""

    def __init__(self, model: Model) -> None:
        self.model = model
        self.circuit = Circuit.of(model)
        self.points = cache(self._points)
        self._most = self.circuit.live({})
        self.plc_inputs = [x for y in model.project.devices if y.module for x in self.inputs(y)]
        poles = {pole.throw[0]: pole for pole in self.circuit.poles}.values()
        self.followers = [x for y in poles if (x := self._follower(y)) and (x.loads or x.inputs)]

    def _points(self, part: Ask) -> set[int]:
        """Return the points of *part*. A pin on no point has the number -1."""
        rec, name = part
        pins = [self.model.collected.pin(rec, pin) for pin in rec.parts[name].pin_names]
        return {self.model.point_of.get(pin, -1) for pin in pins}

    def on(self, part: Ask, live: Set[int]) -> bool:
        """Say whether *part* has power when a source reaches the points *live*: each pin needs one."""
        return self.points(part) <= live

    def inputs(self, rec: DeviceRec) -> tuple[Ask, ...]:
        """Return the inputs of *rec* that have power with every contact closed.

        A type that states its `channels` has only those inputs. Another type
        can't say which of its inputs is a reset, so each of them counts.
        """
        return self._fed(rec, followed(rec))

    def settle(self, at: At, held: Set[Hashable] = frozenset()) -> At:
        """Return the situation *at* after every follower has moved, except those in *held*.

        Without power, one goes to its `off`. With power, it goes to `ON` if *at* has a
        position for it, and else it stays free. All of them move at the same moment.
        """
        moving = [x for x in self.followers if x.mover not in held]

        def step(at: At) -> At:
            live, after = self.circuit.live(at), dict(at)
            for x in moving:
                if not all(self.on(part, live) for part in (*x.loads, *x.inputs)):
                    after[x.mover] = x.off
                elif x.mover in at:
                    after[x.mover] = ON
            return after

        return settled(at, step, lambda at: at, {x.mover: x.rec.tag for x in moving})

    def _follower(self, pole: Pole) -> Follower | None:
        """Return what moves *pole*: a coil, or a device with inputs. All PLC modules are one device."""
        side = pole.key.side
        host, coil = side.rec.named_on or side.rec, coil_of(side.rec, side.name)
        inputs = () if host.module else self.inputs(host)
        if coil is None and not (self.plc_inputs if host.module else inputs and not side.closed):
            return None
        loads = self._fed(coil[0], [coil[1]]) if coil else self._fed(host, names(host, Load))
        return Follower(host, pole.throw[0], loads, inputs, dropped(side.part))

    def _fed(self, rec: DeviceRec, names: Iterable[str]) -> tuple[Ask, ...]:
        """Return the parts *names* that can have power in the drawing. Others may get it elsewhere."""
        return tuple((rec, name) for name in names if self.on((rec, name), self._most))


def dropped(part: Part) -> frozenset[int]:
    """Return where the mover of *part* stands without power."""
    # No position of a lever opens all its contacts, so a lever gets none.
    return frozenset() if isinstance(part, Contact) and part.turn else OFF


def followed(rec: DeviceRec) -> list[str]:
    """Return the inputs that the contacts of *rec* follow: those of its `channels`, or else all."""
    return [name for channel in rec.channels for name in channel] or names(rec, Input)


def names(rec: DeviceRec, role: type[Part]) -> list[str]:
    """Return the name of each part of *rec* that is a *role*, such as `Load`."""
    return [name for name, part in rec.parts.items() if isinstance(part, role)]
