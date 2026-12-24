"""Say what moves each pole of a device, and in which positions of it the pole is closed.

Two poles can be closed together only when they have different movers, or
when one position closes both. `throw_of()` finds the mover on the device
whose tag the rows use. So the contacts of a block that is mounted on a
contactor or on a pushbutton have the mover of that device.

- The coil of a contactor or of a relay moves the parts that the type's
  `moves` lists under it. It has two positions.
- The lever of a selector switch moves each contact with a `Turn`, and has
  the positions of the switch.
- One actuator moves all contacts of a family that the type lists or
  numbers, such as those of a pushbutton or an e-stop. So does the logic of
  a safety relay, which is a type with `channels`. Each has two positions.
- A coil that moves timed contacts has three positions: off, on for longer
  than the delay, and timing. An on delay is timing after the coil turns
  on, while the timed contacts still stand as with the coil off. An off
  delay is timing after the coil turns off, while they still stand as with
  the coil on. The other contacts of the coil, and the poles of a
  contactor, move at once.
- When one coil moves the contacts of two timers, the build knows only that
  all of them are off, or all are on. Any other mix is a position that may
  not exist.
- The heaters of an overload trip its contacts, but the heaters stay closed.
  So the trip contacts have a mover apart from that of the heaters.
- Every other part is a mover of its own. That holds for two contacts that
  a type declares under two names with no `moves`, such as those of a drum
  switch. The two throws of one contact are still never closed together.
"""

from __future__ import annotations

from collections.abc import Hashable
from itertools import combinations

from ferrule.parts import Contact, Load, Through
from ferrule.project import DeviceRec

Throw = tuple[Hashable, frozenset[int], int]
"""The mover of a pole, the positions that close the pole, and the number of positions that surely exist.

Positions count from 0, and the ones that surely exist come first.
"""


def throw_of(rec: DeviceRec, name: str, nc: bool) -> Throw:
    """Return what moves the poles of part *name* of *rec*, or the poles of its NC side when *nc*."""
    host, called = rec.named_part(name)
    part = rec.parts[name]
    if isinstance(part, Contact) and (turn := part.turn) is not None:
        count = len(turn.positions)
        spots = frozenset(i for i in range(count) if (i in turn.closes) != nc)
        return (id(host), "lever"), spots, count
    movers = _movers(rec, name)
    family = isinstance(part, Contact) and (
        host.channels or (host.positions.get(called) or part.position) is not None
    )
    if not movers and not family:
        return (id(rec), "part", name), frozenset({0 if nc else 1}), 2
    timed = [(x, x.delay.way) for x in host.contacts_in(None) if x.delay is not None]
    timers = {id(x.owner): way for x, way in timed if _movers(x.owner, x.part) == movers}
    # Each state lists the groups of contacts that stand as they do with the coil on. A group is
    # one timer's contacts, or None for the contacts with no delay.
    each = [None, *timers]
    counts = (0, len(each), *range(1, len(each)))
    states = [frozenset(x) for n in counts for x in combinations(each, n)]
    if len(timers) == 1:
        ((timer, way),) = timers.items()
        states.remove(frozenset({timer if way == "on" else None}))
    own = None if part.delay is None else id(rec)
    spots = frozenset(i for i, on in enumerate(states) if (own in on) != nc)
    return (id(host), *movers), spots, 3 if len(timers) == 1 else 2


def moved_in_panel(rec: DeviceRec, name: str) -> bool:
    """Say whether something in a panel moves the contact or the poles of part *name* of *rec*.

    That is a coil, the heaters of an overload, or the logic of a safety
    relay. A person or the machine moves the others, such as a pushbutton, a
    limit switch, or the speed switch of a motor.
    """
    host, _ = rec.named_part(name)
    movers = _movers(rec, name)
    return bool(movers or host.channels) and set(host.motors).isdisjoint(movers)


def coil_of(rec: DeviceRec, name: str) -> tuple[DeviceRec, str, frozenset[int]] | None:
    """Return the coil that moves part *name* of *rec*, and the positions in which it surely has power.

    The coil comes as its device and the name of its part. The result is None
    when something else moves the part, or more than one coil does.
    """
    host, _ = rec.named_part(name)
    movers = _movers(rec, name)
    if len(movers) != 1 or not moved_in_panel(rec, name):
        return None
    # The coils of a relay module are parts of the relays that it holds.
    owner, coil = host.names.get(movers[0], (host, movers[0]))
    if not isinstance(owner.parts[coil], Load):
        return None
    ways = {x.delay.way for x in host.contacts_in(None) if x.delay is not None}
    return owner, coil, frozenset({1, 2} if ways == {"on"} else {1})


def trips(rec: DeviceRec, name: str) -> bool:
    """Say whether part *name* of *rec* is the heaters of an overload, whose current moves contacts."""
    part = rec.parts[name]
    return (
        isinstance(part, Through)
        and not isinstance(part, Contact)
        and part.protects is None
        and rec.built_name(name) in rec.moves
    )


def _movers(rec: DeviceRec, name: str) -> tuple[str, ...]:
    """Return the parts that move part *name* of *rec*, on the device whose tag the rows use."""
    host, called = rec.named_part(name)
    listed = rec.built_name(name) if host is rec else called
    return tuple(mover for mover, moved in host.moves.items() if listed in moved)
