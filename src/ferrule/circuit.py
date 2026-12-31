"""The poles of a drawing as links between its points, and the walk that follows them.

`Circuit.flood()` says which points a source reaches, or any other start that the
caller names. Call it for that question, and write no other walk for it.

The build doesn't know which contacts are closed. So every pole counts as closed,
unless the caller says which ones are.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Hashable, Iterable, Iterator, Mapping, Set
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING, NamedTuple, TypeVar

from ferrule.feeders import Side
from ferrule.groups import groups
from ferrule.movers import Throw, throw_of
from ferrule.parts import Load, Pin, Through
from ferrule.project import DeviceRec

if TYPE_CHECKING:
    from ferrule.model import Model

T = TypeVar("T")

At = Mapping[Hashable, frozenset[int]]
"""A situation: where each mover may stand (`movers.throw_of()`). One that it leaves out is free."""


class PoleKey(NamedTuple):
    """The identity of a pole: its device, the name of its part, and its place there.

    The place counts through the part's `poles`, and then through its `nc`. A
    pole has a key whether or not anything is wired to it (`poles_of()`).
    """

    rec: DeviceRec
    name: str
    place: int

    @property
    def part(self) -> Through:
        part = self.rec.parts[self.name]
        assert isinstance(part, Through)
        return part

    @property
    def nc(self) -> bool:
        return self.place >= len(self.part.poles)

    @property
    def pins(self) -> tuple[Pin, Pin]:
        return (*self.part.poles, *self.part.nc)[self.place]

    @property
    def side(self) -> Side:
        """The side of the part that the pole is on. All poles of a side open together."""
        return Side(self.rec, self.name, self.nc)


@dataclass(frozen=True)
class Pole:
    """A pole that lies between two points.

    `ends` are the indexes of the points, and `nodes` are the nodes of the two
    pins. To open a pole, a caller names its `key`.
    """

    key: PoleKey
    ends: tuple[int, int]
    nodes: frozenset[int]

    @property
    def rec(self) -> DeviceRec:
        return self.key.rec

    @property
    def part(self) -> Through:
        return self.key.part

    def closed(self, at: At) -> bool:
        """Say whether the pole can be closed in the situation *at*. A free mover closes each pole."""
        mover, closes, _ = self.throw
        return mover not in at or not closes.isdisjoint(at[mover])

    @cached_property
    def throw(self) -> Throw:
        """What moves the pole, and where it is closed."""
        return throw_of(self.rec, self.key.name, self.key.nc)


def _every(_: Pole) -> bool:
    return True


@dataclass(frozen=True)
class Circuit:
    """The poles that can carry current, and the points with a source.

    `poles` leaves out each resistor that is no path (`resistors()`). `sources`
    has the indexes of the points that a rail or a source pin is on.
    """

    poles: tuple[Pole, ...]
    sources: frozenset[int]

    @classmethod
    def of(cls, model: Model) -> Circuit:
        """Return the circuit of *model*. The first call makes it and keeps it on the model."""
        if model.circuit is None:
            beside = same_pins(pole.key for pole in resistors(model).beside)
            poles = tuple(pole for pole in through_poles(model) if pole.key not in beside)
            model.circuit = cls(poles, frozenset(p.index for p in model.points if p.sources))
        return model.circuit

    def flood(
        self, starts: Mapping[int, frozenset[T]], closed: Callable[[Pole], bool] = _every
    ) -> dict[int, frozenset[T]]:
        """Return the labels that reach each point from *starts* through the poles that are closed.

        *starts* has the labels of each point where a walk starts, such as the
        rails on it. The result has the starts too. A point has the labels of
        every start that reaches it. No walk enters a point with a source of its
        own, so such a point has only the labels that *starts* states for it.
        """
        links = self.links(closed)
        found = dict(starts)
        queue = deque(starts)
        while queue:
            at = queue.popleft()
            for to in links.get(at, ()):
                if to not in found or not found[at] <= found[to]:
                    found[to] = found[at] | found.get(to, frozenset())
                    queue.append(to)
        return found

    def links(self, closed: Callable[[Pole], bool] = _every) -> dict[int, set[int]]:
        """Return the points that each point feeds through one closed pole.

        A point with a source of its own takes nothing through a pole.
        """
        links: dict[int, set[int]] = {}
        for pole in self.poles:
            if closed(pole):
                for at, to in (pole.ends, pole.ends[::-1]):
                    if to not in self.sources:
                        links.setdefault(at, set()).add(to)
        return links

    def reached(self, opened: Set[PoleKey] = frozenset()) -> set[int]:
        """Return the points that a source reaches while the poles in *opened* are open."""
        live = dict.fromkeys(self.sources, frozenset[None]())
        return set(self.flood(live, lambda pole: pole.key not in opened))

    def live(self, at: At) -> set[int]:
        """Return the points that a source reaches in the situation *at*."""
        live = dict.fromkeys(self.sources, frozenset[None]())
        return set(self.flood(live, lambda pole: pole.closed(at)))

    def powered(self, ends: Set[int], opened: Set[PoleKey] = frozenset()) -> bool:
        """Say whether a source reaches every point in *ends* while the poles in *opened* are open."""
        return ends <= self.reached(opened)


def poles_of(rec: DeviceRec, names: Iterable[str], nc: bool = False) -> list[PoleKey]:
    """Return every pole of the parts *names* of *rec*, and with *nc* the poles of their NC side."""
    parts = [(name, part) for name in names if isinstance(part := rec.parts.get(name), Through)]
    return [PoleKey(rec, n, i) for n, p in parts for i in range(len(p.poles) + nc * len(p.nc))]


def through_poles(model: Model) -> Iterator[Pole]:
    """Yield each pole that lies between two points, also a resistor that is no path."""
    for rec in model.project.devices:
        for key in poles_of(rec, rec.parts, nc=True):
            nodes = [model.collected.pin(rec, pin.name) for pin in key.pins]
            a, b = map(model.point_of.get, nodes)
            if a is not None and b is not None and a != b:
                yield Pole(key, (a, b), frozenset(nodes))


def same_pins(keys: Iterable[PoleKey]) -> frozenset[PoleKey]:
    """Return *keys*, and each other pole that has the same two pins as one of them.

    The build opens and drops such poles together. An example is a resistor
    that a type puts across its own contact.
    """
    taken: dict[DeviceRec, set[frozenset[str]]] = {}
    for key in keys:
        taken.setdefault(key.rec, set()).add(_pins(key))
    return frozenset(
        key
        for rec, pins in taken.items()
        for key in poles_of(rec, rec.parts, nc=True)
        if _pins(key) in pins
    )


def _pins(key: PoleKey) -> frozenset[str]:
    return frozenset(pin.name for pin in key.pins)


@dataclass(frozen=True)
class Resistors:
    """The poles of resistors that are no path, and the points past the others."""

    beside: tuple[Pole, ...]
    dropped: frozenset[int]


def resistors(model: Model) -> Resistors:
    """Decide once which poles of `parts.Resistance` are wires, with every contact closed.

    A pole is a wire when one of its ends gets a source only through it. When
    both ends get one without it, as beside a contact, it is no path. So it
    shorts nothing. Where either of two poles can be the wire, one across a
    load comes last, and one with a source at an end comes first. Between two
    that are equal in both, such as one in each of two ways to a load, the
    name of the device decides.
    """
    if model.resistors is None:
        at, devices = model.point_of, model.project.devices
        links, poles = list[tuple[int, int]](), list[Pole]()
        for pole in through_poles(model):
            if pole.part.resists:
                poles.append(pole)
            else:
                links.append(pole.ends)
        near = groups(links)
        loads = [
            {near(at.get(model.collected.pin(rec, pin), -1)) for pin in part.pin_names}
            for rec in devices
            for part in rec.parts.values()
            if poles and isinstance(part, Load)
        ]
        # The point -1 stands for every source.
        links += [(-1, point.index) for point in model.points if point.sources]
        fed = joined = groups(links)

        def order(pole: Pole) -> tuple[bool, bool, list[int]]:
            a, b = pole.ends
            across = any({near(a), near(b)} <= load for load in loads)
            return across, -1 not in (fed(a), fed(b)), sorted(pole.nodes)

        beside = list[Pole]()
        for pole in sorted(poles, key=order):
            a, b = pole.ends
            if joined(a) == joined(b):
                beside.append(pole)
            links.append((a, b))
            joined = groups(links)
        dropped = frozenset(x for x in at.values() if joined(x) == -1 != fed(x))
        model.resistors = Resistors(tuple(beside), dropped)
    return model.resistors
